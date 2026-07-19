"""Ingest a single-match segment: raw lines -> ARF -> persisted match.

Shared by the live watcher and the upload path so both produce identical results.
Each segment's raw lines are written to a per-match `.txt` under the upload dir
(keeping the raw source), run through the deterministic pipeline, and saved via
the active store backend. The LLM is never involved here.

Also the one shared seam that triggers spell_import.dispatch_import (see that
module) - any spell this match references but the spell DB doesn't have yet
gets fetched from Wowhead in a background thread, so both the upload path and
the watcher get auto-import for free without duplicating the hook.

Also the one shared seam for duplicate-match detection: a re-upload of the
same log, or a live-watcher restart with fromStart=true over a file whose
matches were already ingested, would otherwise create full duplicates (the
id below is randomly suffixed, not content-derived). Stage 1 alone
(`analysis.build_replay_only`) is cheap and already gives us
`Replay.match_key()` (ARF >= 1.6) - a stable identity from the gate-open
timestamp + roster GUIDs - so a duplicate is recognized and the expensive
stages (state engine / events / mistakes / stats / context) are skipped
entirely rather than run and then discarded.

Also the one shared seam for optional ArenaAnalytics enrichment
(faction/race/rated-or-skirmish/MMR/rating - see analyzer/arena_analytics.py).
Resolution order: a per-user snapshot uploaded by the desktop client
(`config.arena_analytics_upload_path(user_id)`, written by
routers/matches.py: upload_match) if present, else the local single-machine
fallback `settings.arena_analytics_path()` (Settings-UI override, else
`WINCONDITION_ARENA_ANALYTICS_PATH`) for the in-process watcher, where there's
no uploading user to scope a per-user file to.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

from analyzer import arena_analytics

from . import analysis, config, settings, spell_import, store

log = logging.getLogger(__name__)


@lru_cache(maxsize=8)
def _load_arena_analytics_cached(path_str: str, mtime: float) -> list[dict]:
    # mtime is part of the cache key so an addon re-save (or a fresh
    # client upload / a Settings-UI path change) invalidates the entry -
    # mirrors store_file.py's _load_cached pattern. maxsize=8 (not 1): one
    # entry per uploading user is realistic now that the path is per-user,
    # not a single global process-wide setting.
    return arena_analytics.load_matches(path_str)


def _resolve_arena_analytics_path(user_id: Optional[str]):
    if user_id:
        per_user = config.arena_analytics_upload_path(user_id)
        if per_user.is_file():
            return per_user
    return settings.arena_analytics_path()


def _enrich_from_arena_analytics(replay, user_id: Optional[str]) -> bool:
    """Best-effort: never lets a parse/correlation problem block ingestion -
    the combat log is still the source of truth, this is purely additive.
    Returns whether enrichment actually applied, so callers (jobs.py) can
    report it to the client."""
    path = _resolve_arena_analytics_path(user_id)
    if not path:
        return False
    try:
        mtime = path.stat().st_mtime
        aa_matches = _load_arena_analytics_cached(str(path), mtime)
        aa_match = arena_analytics.find_match(aa_matches, replay)
        if aa_match:
            arena_analytics.enrich_replay(replay, aa_match)
            return True
        return False
    except Exception:
        log.exception("ArenaAnalytics enrichment failed for this match - "
                      "continuing without it")
        return False


def ingest_segment(lines: list[str], start_dt: Optional[datetime] = None,
                   user_id: Optional[str] = None,
                   prefix: str = "match") -> tuple[str, dict, bool, bool]:
    """Persist one match segment. Returns
    (match_id, arf_document, is_duplicate, enriched).

    On a duplicate, ``match_id``/``arf_document`` are the *existing* match's,
    not a new one - nothing new was stored, and ``enriched`` reflects that
    existing doc's current state (not a fresh attempt). ``user_id`` scopes
    both the duplicate lookup and the save (Phase A multi-tenancy); ``None``
    is only meaningful on the file backend, which ignores it.
    """
    when = start_dt or datetime.now()
    match_id = f"{prefix}-{when:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    log_path = config.UPLOAD_DIR / f"{match_id}.txt"
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    replay = analysis.build_replay_only(str(log_path))
    key = replay.match_key()
    existing_id = store.find_by_key(key, user_id) if key else None
    if existing_id is not None:
        log_path.unlink(missing_ok=True)  # don't keep an orphaned raw copy
        existing_doc = store.load_arf(existing_id, user_id)
        already_enriched = existing_doc.get("metadata", {}).get("matchType") is not None
        return existing_id, existing_doc, True, already_enriched

    enriched = _enrich_from_arena_analytics(replay, user_id)

    doc, prompt = analysis.analyze_replay(replay)
    store.save(match_id, doc, user_id, prompt)
    spell_import.dispatch_import(doc)
    return match_id, doc, False, enriched


def backfill_arena_analytics(user_id: Optional[str], path: Path, *,
                             limit: int = 50) -> int:
    """Re-attempt enrichment on this user's still-unenriched matches against
    `path` (an ArenaAnalytics SavedVariables snapshot that just changed -
    see routers/matches.py's mtime-diff trigger). Each match's full-precision
    Replay is re-derived from its preserved raw log
    (`config.UPLOAD_DIR/<id>.txt`) rather than the ARF's already-rounded
    metadata, since correlation needs second-precision timestamps. Best-
    effort per match - one bad match must never abort the rest of the batch.
    Returns how many matches were newly enriched.
    """
    try:
        aa_matches = _load_arena_analytics_cached(str(path), path.stat().st_mtime)
    except Exception:
        log.exception("ArenaAnalytics backfill: couldn't load %s", path)
        return 0

    enriched_count = 0
    for match_id in store.list_unenriched_ids(user_id, limit):
        log_path = config.UPLOAD_DIR / f"{match_id}.txt"
        if not log_path.is_file():
            continue
        try:
            replay = analysis.build_replay_only(str(log_path))
            aa_match = arena_analytics.find_match(aa_matches, replay)
            if aa_match is None:
                continue
            arena_analytics.enrich_replay(replay, aa_match)
            doc = store.load_arf(match_id, user_id)
            doc["metadata"] = replay.metadata()
            store.save(match_id, doc, user_id, store.load_prompt(match_id, user_id))
            enriched_count += 1
        except Exception:
            log.exception("ArenaAnalytics backfill failed for match %s - "
                          "continuing with the rest", match_id)
    return enriched_count
