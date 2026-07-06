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
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from . import analysis, config, spell_import, store


def ingest_segment(lines: list[str], start_dt: Optional[datetime] = None,
                   prefix: str = "match") -> tuple[str, dict, bool]:
    """Persist one match segment. Returns (match_id, arf_document, is_duplicate).

    On a duplicate, ``match_id``/``arf_document`` are the *existing* match's,
    not a new one - nothing new was stored.
    """
    when = start_dt or datetime.now()
    match_id = f"{prefix}-{when:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    log_path = config.UPLOAD_DIR / f"{match_id}.txt"
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    replay = analysis.build_replay_only(str(log_path))
    key = replay.match_key()
    existing_id = store.find_by_key(key) if key else None
    if existing_id is not None:
        log_path.unlink(missing_ok=True)  # don't keep an orphaned raw copy
        return existing_id, store.load_arf(existing_id), True

    doc, prompt = analysis.analyze_replay(replay)
    store.save(match_id, doc, prompt)
    spell_import.dispatch_import(doc)
    return match_id, doc, False
