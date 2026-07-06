"""File-mode side index: matchKey -> match_id (backend/app/ingest.py's
duplicate-match check).

`store_file.py` has no lightweight metadata scan - `summary()` opens and
fully parses the whole `*.arf.json` per match (confirmed: no separate index
file exists otherwise), so a naive "scan every stored match for a matching
key" dedup check would open every match's full ARF document on every single
ingest. This module keeps a tiny `{matchKey: match_id}` JSON file
(`out/_match_index.json`) instead, updated incrementally by `store_file.py`'s
`save()`/`delete()`.

Mirrors analyzer/spell_store.py's atomic-write pattern (temp file +
os.replace, so a crash mid-write never corrupts the index) - deliberately
the same shape, just keyed and located differently.

A missing/corrupt index file is treated as empty rather than an error: it
self-heals as matches get (re-)saved. It can only ever miss matches ingested
after ARF 1.6 (matchKey didn't exist before), so there is no
rebuild-by-scanning-every-file utility - see the plan's stated limitation.
"""

from __future__ import annotations

import json
import os
import threading
import uuid

from . import config

_LOCK = threading.Lock()
_INDEX_PATH = config.OUT_DIR / "_match_index.json"


def _load() -> dict[str, str]:
    try:
        return json.loads(_INDEX_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(data: dict[str, str]) -> None:
    tmp_path = _INDEX_PATH.with_name(
        f"{_INDEX_PATH.name}.tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}")
    tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    os.replace(tmp_path, _INDEX_PATH)


def lookup(key: str) -> str | None:
    return _load().get(key)


def record(key: str | None, match_id: str) -> None:
    """Index ``match_id`` under ``key``. No-ops if ``key`` is None (a match
    with no parseable gate-open moment has no matchKey to dedup on)."""
    if key is None:
        return
    with _LOCK:
        data = _load()
        data[key] = match_id
        _write(data)


def remove(match_id: str) -> None:
    """Drop any entry pointing at ``match_id`` (store_file.py's delete())."""
    with _LOCK:
        data = _load()
        keys = [k for k, v in data.items() if v == match_id]
        if not keys:
            return
        for k in keys:
            del data[k]
        _write(data)
