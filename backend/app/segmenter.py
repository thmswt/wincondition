"""Combat-log match segmentation — split a log into per-match line segments.

Shared by the live watcher (fed incrementally, line by line) and the upload path
(whole file at once). This client has **no** `ARENA_MATCH_START/END` markers, so
boundaries are detected structurally:

  * **start**: a `ZONE_CHANGE` into an arena map, or the first `Arena Preparation`
    aura (fallback when the zone change isn't captured).
  * **end**: a team wipe (every seen player on one side is dead), a `ZONE_CHANGE`
    out of the arena, a new arena starting, or `flush()` (end of input / idle).

`MatchSegmenter` is a pure state machine — no I/O, no threading. `feed(line)`
returns a completed segment when a match just ended; `flush()` closes an open
match. `segment_file(path)` runs a whole file through it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

# Repo root is on sys.path via config; these are the parser's robust primitives.
from analyzer.parser import _TS_RE, _parse_timestamp, _split_csv

# TBC/WotLK arena instance map ids (ZONE_CHANGE arg 1).
ARENA_MAP_IDS = {559, 562, 572, 617, 618}

# Object flags we need (mirror analyzer/parser.py).
_FLAG_PLAYER = 0x400
_FLAG_FRIENDLY = 0x10
_FLAG_HOSTILE = 0x40

# A segment must clear these bars before it's worth running the pipeline, so stray
# zone changes / aborted matches don't produce junk ARF docs.
MIN_SEGMENT_LINES = 50


def quick_parse(line: str) -> Optional[tuple]:
    """Cheap parse -> (timestamp, subevent, fields). None for non-event lines."""
    m = _TS_RE.match(line.rstrip("\r\n"))
    if not m:
        return None
    date_s, time_s, payload = m.groups()
    fields = _split_csv(payload)
    try:
        ts = _parse_timestamp(date_s, time_s)
    except Exception:
        ts = None
    return ts, fields[0], fields


def _flags(token: str) -> int:
    return int(token, 16) if token.startswith("0x") else 0


def _safe_int(token: str) -> Optional[int]:
    try:
        return int(token)
    except (TypeError, ValueError):
        return None


class MatchSegmenter:
    """Splits a combat log into per-match segments. Stateful; not thread-safe."""

    def __init__(self) -> None:
        self.in_arena = False
        self.map = "Unknown"
        self.start_dt: Optional[datetime] = None
        self._buffer: list[str] = []
        self._teams: dict[str, str] = {}     # player guid -> friendly/enemy
        self._dead: set[str] = set()

    def feed(self, line: str) -> Optional[dict]:
        """Process one line. Returns a completed segment dict if a match just
        ended on this line (including the previous one when a new arena begins)."""
        parsed = quick_parse(line)
        if parsed is None:
            if self.in_arena:
                self._buffer.append(line)
            return None
        ts, sub, fields = parsed

        if not self.in_arena:
            if self._is_arena_start(sub, fields):
                self._begin(ts, sub, fields, line)
            return None

        # Already recording.
        if sub == "ZONE_CHANGE":
            mapid = _safe_int(fields[1]) if len(fields) > 1 else None
            if mapid in ARENA_MAP_IDS:
                # map only just became known (prep-started segment), don't restart
                if self.map == "Unknown" and len(self._buffer) < MIN_SEGMENT_LINES:
                    self.map = fields[2] if len(fields) > 2 else self.map
                    self._buffer.append(line)
                    return None
                seg = self._close("new arena started")
                self._begin(ts, sub, fields, line)
                return seg
            # zoned out of the arena
            self._buffer.append(line)
            return self._close("left arena")

        self._buffer.append(line)
        self._track(sub, fields)
        if self._team_wiped():
            return self._close("team wiped")
        return None

    def flush(self, reason: str = "end of log") -> Optional[dict]:
        """Close an open match (end of file / idle). None if not recording."""
        return self._close(reason) if self.in_arena else None

    # -- internals ---------------------------------------------------------
    def _is_arena_start(self, sub: str, fields: list[str]) -> bool:
        if sub == "ZONE_CHANGE" and len(fields) > 1:
            return _safe_int(fields[1]) in ARENA_MAP_IDS
        if sub in ("SPELL_AURA_APPLIED", "SPELL_AURA_REFRESH") and len(fields) > 10:
            return fields[10] == "Arena Preparation"
        return False

    def _begin(self, ts, sub: str, fields: list[str], line: str) -> None:
        self.in_arena = True
        self._buffer = [line]
        self._teams = {}
        self._dead = set()
        self.start_dt = ts
        self.map = (fields[2] if sub == "ZONE_CHANGE" and len(fields) > 2
                    else "Unknown")
        self._track(sub, fields)

    def _close(self, reason: str) -> dict:
        seg = {
            "lines": self._buffer,
            "map": self.map,
            "start_dt": self.start_dt,
            "had_death": bool(self._dead),
            "reason": reason,
        }
        self.in_arena = False
        self._buffer = []
        self._teams = {}
        self._dead = set()
        self.map = "Unknown"
        self.start_dt = None
        return seg

    def _track(self, sub: str, fields: list[str]) -> None:
        if len(fields) < 8:
            return
        self._note_team(fields[1], fields[3])
        self._note_team(fields[5], fields[7])
        if sub == "UNIT_DIED" and fields[5].startswith("Player-"):
            self._dead.add(fields[5])

    def _note_team(self, guid: str, flag_token: str) -> None:
        if not guid.startswith("Player-") or guid in self._teams:
            return
        flags = _flags(flag_token)
        if not flags & _FLAG_PLAYER:
            return
        if flags & _FLAG_FRIENDLY:
            self._teams[guid] = "friendly"
        elif flags & _FLAG_HOSTILE:
            self._teams[guid] = "enemy"

    def _team_wiped(self) -> bool:
        friendly = {g for g, t in self._teams.items() if t == "friendly"}
        enemy = {g for g, t in self._teams.items() if t == "enemy"}
        if not friendly or not enemy:
            return False
        return friendly <= self._dead or enemy <= self._dead


def plausible(seg: dict) -> bool:
    """A segment worth running the pipeline on: long enough and someone died."""
    return len(seg["lines"]) >= MIN_SEGMENT_LINES and seg["had_death"]


def segment_file(path: str) -> list[dict]:
    """Split a whole combat log into match segments (all of them, unfiltered).

    Callers filter with `plausible()`. Used by the upload path; a single-match
    log yields one segment, so it's backwards compatible.
    """
    seg = MatchSegmenter()
    out: list[dict] = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line.strip():
                continue
            try:
                done = seg.feed(line)
            except Exception:
                continue  # never let one malformed line abort segmentation
            if done is not None:
                out.append(done)
    last = seg.flush()
    if last is not None:
        out.append(last)
    return out
