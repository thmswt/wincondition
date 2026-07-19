"""Live combat-log watcher — auto-ingest arena matches as they finish.

Tails the newest `WoWCombatLog*.txt` and feeds it to the shared `MatchSegmenter`
(the same boundary logic the upload path uses). When a match completes it ingests
the segment via `ingest.ingest_segment` — so a watched match is indistinguishable
from an uploaded one, and the LLM still never sees the raw log.

This module owns only the live concerns: file tailing, the worker thread, status,
the idle backstop, and crash guards. Boundary detection lives in `segmenter.py`.

Status is a tiny state machine the UI polls: offline (stopped) / online (watching,
no arena) / recording (a match is in progress).
"""

from __future__ import annotations

import threading
import time
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional

from . import config, ingest, segmenter


class WatcherState(str, Enum):
    OFFLINE = "offline"      # not running
    ONLINE = "online"        # running, watching, no arena in progress
    RECORDING = "recording"  # an arena match is currently being captured


class Watcher:
    """A single background thread tailing the live log. Thread-safe status."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

        # --- published status (guard with _lock) ---
        self._state = WatcherState.OFFLINE
        self._log_file: Optional[str] = None
        self._current: Optional[dict] = None    # match being recorded
        self._last: Optional[dict] = None        # last ingested match
        self._ingested = 0
        self._duplicates = 0   # segments recognized as already-imported matches
        self._error: Optional[str] = None
        self._message: Optional[str] = None

        # --- segmentation (thread-only) ---
        self._seg = segmenter.MatchSegmenter()
        self._last_line_t = 0.0   # monotonic time of last in-arena line (idle backstop)

    # -- control -----------------------------------------------------------
    def start(self, from_start: bool = False) -> dict:
        """Start watching. from_start replays the current file from its top
        (useful for testing against an existing log); default tails new lines."""
        with self._lock:
            if self._thread and self._thread.is_alive():
                return self._status_locked()
            self._stop.clear()
            self._error = None
            self._message = None
            self._state = WatcherState.ONLINE  # reflect immediately; thread confirms
            self._seg = segmenter.MatchSegmenter()  # fresh state per run
            self._thread = threading.Thread(
                target=self._run, args=(from_start,), name="arena-watcher",
                daemon=True,
            )
            self._thread.start()
        return self.status()

    def stop(self) -> dict:
        self._stop.set()
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=config.WATCHER_POLL_SECONDS + 2)
        with self._lock:
            self._state = WatcherState.OFFLINE
            self._current = None
            self._message = None
        return self.status()

    def status(self) -> dict:
        with self._lock:
            return self._status_locked()

    def _status_locked(self) -> dict:
        return {
            "state": self._state.value,
            "running": self._state != WatcherState.OFFLINE,
            "logDir": str(config.WOW_LOG_DIR),
            "logFile": self._log_file,
            "currentMatch": self._current,
            "lastMatch": self._last,
            "matchesIngested": self._ingested,
            "duplicatesSkipped": self._duplicates,
            "error": self._error,
            "message": self._message,
        }

    def _set(self, **kw) -> None:
        with self._lock:
            for k, v in kw.items():
                setattr(self, f"_{k}", v)

    # -- main loop ---------------------------------------------------------
    def _newest_log(self) -> Optional[Path]:
        try:
            logs = sorted(
                config.WOW_LOG_DIR.glob("WoWCombatLog*.txt"),
                key=lambda p: p.stat().st_mtime,
            )
        except OSError:
            return None
        return logs[-1] if logs else None

    def _run(self, from_start: bool) -> None:
        self._set(state=WatcherState.ONLINE, error=None,
                  message=None if config.WOW_LOG_DIR.is_dir()
                  else "log directory not found")
        active: Optional[Path] = None
        offset = 0
        leftover = ""
        first = True

        try:
            while not self._stop.is_set():
                newest = self._newest_log()
                if newest != active:
                    self._finalize_open("log file rotated")
                    active = newest
                    leftover = ""
                    if active is None:
                        self._set(log_file=None, message="waiting for combat log")
                    else:
                        try:
                            size = active.stat().st_size
                        except OSError:
                            size = 0
                        # Initial file: tail from end (live) unless from_start. A
                        # new file later is a fresh session -> read it whole.
                        offset = size if (first and not from_start) else 0
                        self._set(log_file=active.name, message=None)
                    first = False

                if active is not None:
                    offset, leftover = self._read_new(active, offset, leftover)

                # Backstop: a match that ends without a wipe / zone-change-out
                # must not leave us stuck "Recording" forever.
                if (self._seg.in_arena and self._last_line_t
                        and time.monotonic() - self._last_line_t
                        > config.WATCHER_IDLE_FINALIZE_SECONDS):
                    self._finalize_open("idle timeout")

                self._stop.wait(config.WATCHER_POLL_SECONDS)
        except Exception as exc:  # never die silently mid-arena -> would freeze UI
            self._set(error=f"watcher crashed: {type(exc).__name__}: {exc}",
                      state=WatcherState.OFFLINE, current=None)
            return

        with self._lock:
            self._state = WatcherState.OFFLINE
            self._current = None

    def _read_new(self, path: Path, offset: int, leftover: str) -> tuple[int, str]:
        try:
            with open(path, "rb") as fh:
                fh.seek(0, 2)
                end = fh.tell()
                if end < offset:          # file truncated / replaced in place
                    offset, leftover = 0, ""
                fh.seek(offset)
                data = fh.read()
                offset = fh.tell()
        except OSError as exc:
            self._set(error=f"read error: {exc}")
            return offset, leftover

        text = leftover + data.decode("utf-8", "replace")
        lines = text.split("\n")
        leftover = lines.pop()            # trailing partial line, if any
        for line in lines:
            if not line.strip():
                continue
            try:
                self._handle_line(line)
            except Exception as exc:
                # One malformed line must never kill the watcher / freeze it in
                # "Recording" — log it and keep going.
                self._set(error=f"line parse error: {type(exc).__name__}: {exc}")
        return offset, leftover

    # -- segmentation glue -------------------------------------------------
    def _handle_line(self, line: str) -> None:
        seg = self._seg.feed(line)
        self._sync_status()           # reflect arena state before the (slow) ingest
        if seg is not None:
            self._complete(seg)

    def _finalize_open(self, reason: str) -> None:
        """Close an open match (file rotation / idle) and ingest it."""
        seg = self._seg.flush(reason)
        self._sync_status()
        if seg is not None:
            self._complete(seg)

    def _sync_status(self) -> None:
        """Reconcile published state with the segmenter's in_arena flag."""
        if self._seg.in_arena:
            self._last_line_t = time.monotonic()
            cur = {
                "map": self._seg.map,
                "startedAt": (self._seg.start_dt.isoformat()
                              if self._seg.start_dt else None),
            }
            if self._state != WatcherState.RECORDING or self._current != cur:
                self._set(state=WatcherState.RECORDING, current=cur, message=None)
        elif self._state == WatcherState.RECORDING:
            self._set(state=WatcherState.ONLINE, current=None)

    def _complete(self, seg: dict) -> None:
        if not segmenter.plausible(seg):
            self._set(message=f"discarded short segment ({seg['reason']})")
            return
        try:
            # No authenticated request context in this background thread; the
            # watcher is only ever mounted when store.backend != "postgres"
            # (see main.py's gating), and store_file.py ignores user_id
            # entirely, so None is the right value here regardless.
            match_id, doc, is_duplicate, _ = ingest.ingest_segment(
                seg["lines"], seg["start_dt"], user_id=None, prefix="live")
        except Exception as exc:  # never let an ingest error kill the thread
            self._set(error=f"ingest failed: {type(exc).__name__}: {exc}")
            return
        with self._lock:
            if is_duplicate:
                self._duplicates += 1
                self._message = f"skipped already-imported match ({match_id})"
            else:
                self._ingested += 1
                self._message = None
            self._last = {
                "id": match_id,
                "map": doc.get("metadata", {}).get("map", seg["map"]),
                "ingestedAt": datetime.now().isoformat(),
            }
            self._error = None


# Module-level singleton the routers drive.
watcher = Watcher()
