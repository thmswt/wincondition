"""Auto-import spells a newly-ingested match references but the spell DB
doesn't have yet - fetched from Wowhead in a background thread so ingestion
(and the UI polling it) is never blocked.

Hooked once, from `ingest.ingest_segment`, right after a match's ARF doc is
produced and stored (`backend/app/ingest.py`) - the one seam both the upload
job (`backend/app/jobs.py`) and the live watcher (`backend/app/watcher.py`)
already share, so both get this for free.

Design notes:
  * `dispatch_import` only does an in-memory scan of the already-built ARF
    dict (no I/O) before deciding whether to spawn a thread - it must never
    add latency to the ingest path itself.
  * The actual fetch runs on a dedicated `threading.Thread`, not FastAPI's
    `BackgroundTasks` pool (which `jobs.run` already uses for uploads) and not
    inline on the watcher's own tailing thread - a slow Wowhead retry storm
    (analyzer/wowhead.py backs off up to ~3x40s) must not starve either of
    those.
  * A fetch failure is fully isolated: it can never affect the match's own
    ingestion/job status. Failed ids get a short cooldown (avoid hammering
    Wowhead every time the same still-missing id recurs) and self-heal
    whenever a later match references the same spell once it's curated.
  * In-process dedup only (a lock-guarded set) - consistent with jobs.py's
    own documented single-process scope, no distributed locking needed.
"""

from __future__ import annotations

import logging
import os
import threading
import time

from analyzer import spell_build, spell_store

from . import config, spells_repo

log = logging.getLogger(__name__)


def _use_pg() -> bool:
    return os.environ.get("WINCONDITION_STORAGE", "file").strip().lower() in (
        "pg", "postgres", "postgresql")


_LOCK = threading.Lock()
_IN_FLIGHT: set[int] = set()
_RECENT_FAILURES: dict[int, float] = {}
_FAILURE_COOLDOWN_S = 600.0

_imported_total = 0
_failed_total = 0


def dispatch_import(doc: dict) -> None:
    """Scan a just-ingested ARF doc for spell ids missing from the DB and
    fetch+import them in the background. Pure in-memory scan on this thread;
    the network fetch (if any) happens on a spawned daemon thread."""
    if not config.SPELL_AUTOIMPORT_ENABLED:
        return
    candidates = _collect_candidates(doc)
    if candidates:
        threading.Thread(
            target=_worker, args=(candidates,), daemon=True, name="spell-import"
        ).start()


def _collect_candidates(doc: dict) -> dict[int, str]:
    """{spellId: name} for every distinct spell-prefixed event in the doc."""
    out: dict[int, str] = {}
    for entry in (*doc.get("castTimeline", ()), *doc.get("arenaEvents", ())):
        sid = entry.get("spellId")
        name = entry.get("spell")
        if sid is not None and name and sid not in out:
            out[sid] = name
    return out


def _worker(candidates: dict[int, str]) -> None:
    for sid, name in candidates.items():
        _import_one(sid, name)


def _import_one(sid: int, name: str) -> None:
    global _imported_total, _failed_total

    if spells_repo.by_id(sid) is not None:
        return  # another writer (or a prior match) already added it

    with _LOCK:
        if sid in _IN_FLIGHT:
            return
        last_fail = _RECENT_FAILURES.get(sid)
        if last_fail is not None and time.monotonic() - last_fail < _FAILURE_COOLDOWN_S:
            return
        _IN_FLIGHT.add(sid)

    try:
        record = spell_build.build_one(
            sid, name.lower(), prior_rec=None, id_source="log", scrape=True,
            warn=lambda msg: log.info("spell import: %s", msg),
        )
        if record is None:
            raise RuntimeError(f"id {sid} ({name}) did not resolve on Wowhead")

        if _use_pg():
            spells_repo.upsert(record)
            spells_repo.sync_analyzer_cache()
        else:
            spell_store.append_spell(record)

        log.info("spell import: added '%s' (id %s)", record["name"], sid)
        with _LOCK:
            _RECENT_FAILURES.pop(sid, None)
            _imported_total += 1
    except Exception:
        log.exception("spell import: failed for id %s (%s)", sid, name)
        with _LOCK:
            _RECENT_FAILURES[sid] = time.monotonic()
            _failed_total += 1
    finally:
        with _LOCK:
            _IN_FLIGHT.discard(sid)


def status() -> dict:
    """Surfaced via GET /health - both ingest entry points share this, unlike
    a per-job field which would only cover the upload path."""
    with _LOCK:
        return {
            "enabled": config.SPELL_AUTOIMPORT_ENABLED,
            "pending": len(_IN_FLIGHT),
            "importedTotal": _imported_total,
            "failedTotal": _failed_total,
            "recentFailures": len(_RECENT_FAILURES),
        }
