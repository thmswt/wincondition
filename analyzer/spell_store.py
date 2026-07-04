"""Write-side counterpart to spells.py's read-side cache - the file-mode
persistence path for backend/app/spell_import.py's auto-import (Postgres mode
uses backend/app/spells_repo.py's upsert() instead).

spells.json is otherwise always a full rewrite (build_spell_db.py loads
everything, rewrites everything); this module adds the one thing that full
rewrite doesn't support - safely appending a single new spell from a running
process without clobbering a concurrent writer or corrupting the file if the
process dies mid-write.
"""

from __future__ import annotations

import json
import os
import threading
import uuid

from . import spells

_LOCK = threading.Lock()


def append_spell(record: dict) -> bool:
    """Add or refresh ``record`` (a spells.json-shaped dict) in spells.json.
    Matched by spellID first, then by name (a spell can already be present as
    a pipeline-only stub with no resolved id, and this may be the first time
    it gets one - a plain "skip if the name exists" would leave that stub
    permanently unresolved). Returns True if the file was modified (a new
    spell was added, or an existing record was refreshed with different
    data), False if an identical record was already present.

    Atomic: writes to a sibling temp file and renames it into place (safe on
    both POSIX and Windows), so a crash mid-write never leaves a truncated
    spells.json. Reloads analyzer.spells' cache afterwards so this process's
    own next lookup sees the change immediately.
    """
    with _LOCK:
        path = spells._DB_PATH
        try:
            records = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            records = []

        sid = record.get("spellID")
        name_lower = (record.get("name") or "").lower()
        match_idx = next(
            (i for i, r in enumerate(records)
             if (sid is not None and r.get("spellID") == sid)
             or (name_lower and (r.get("name") or "").lower() == name_lower)),
            None,
        )

        if match_idx is not None:
            if records[match_idx] == record:
                return False  # already exactly this - nothing to write
            records[match_idx] = record
        else:
            records.append(record)

        records.sort(key=lambda r: (r.get("name") or "").lower())

        tmp_path = path.with_name(f"{path.name}.tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}")
        tmp_path.write_text(
            json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp_path, path)

    spells.reload()
    return True
