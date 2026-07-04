"""Ingest a single-match segment: raw lines -> ARF -> persisted match.

Shared by the live watcher and the upload path so both produce identical results.
Each segment's raw lines are written to a per-match `.txt` under the upload dir
(keeping the raw source), run through the deterministic pipeline, and saved via
the active store backend. The LLM is never involved here.

Also the one shared seam that triggers spell_import.dispatch_import (see that
module) - any spell this match references but the spell DB doesn't have yet
gets fetched from Wowhead in a background thread, so both the upload path and
the watcher get auto-import for free without duplicating the hook.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from . import analysis, config, spell_import, store


def ingest_segment(lines: list[str], start_dt: Optional[datetime] = None,
                   prefix: str = "match") -> tuple[str, dict]:
    """Persist one match segment. Returns (match_id, arf_document)."""
    when = start_dt or datetime.now()
    match_id = f"{prefix}-{when:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    log_path = config.UPLOAD_DIR / f"{match_id}.txt"
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    doc, prompt = analysis.analyze_log(str(log_path))
    store.save(match_id, doc, prompt)
    spell_import.dispatch_import(doc)
    return match_id, doc
