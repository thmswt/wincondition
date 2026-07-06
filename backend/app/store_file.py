"""File-backed match repository (Phase 1).

ARF documents live as `<out>/<id>.arf.json` with their LLM prompt alongside as
`<id>.prompt.txt`. The match id is simply the filename stem. This is the only
module that touches the filesystem for match data; the Postgres backend
(`store_pg.py`) implements the same surface and `store.py` picks between them.

Reads are cached by (path, mtime) so repeatedly serving the same large ARF (the
sample has 1,553 snapshots) doesn't re-parse JSON every request.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from . import config
from . import match_index

_ARF_SUFFIX = ".arf.json"
_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class MatchNotFound(Exception):
    """Raised when no ARF document exists for the requested id."""


def _arf_path(match_id: str) -> Path:
    return config.OUT_DIR / f"{match_id}{_ARF_SUFFIX}"


def _prompt_path(match_id: str) -> Path:
    return config.OUT_DIR / f"{match_id}.prompt.txt"


def _report_path(match_id: str) -> Path:
    return config.OUT_DIR / f"{match_id}.coaching.json"


def valid_id(match_id: str) -> bool:
    """Guard against path traversal — ids are filename stems, nothing else."""
    return bool(_ID_RE.match(match_id)) and ".." not in match_id


@lru_cache(maxsize=64)
def _load_cached(path_str: str, mtime: float) -> dict:
    # mtime is part of the cache key so edits/overwrites invalidate the entry.
    with open(path_str, encoding="utf-8") as fh:
        return json.load(fh)


def list_ids() -> list[str]:
    """All known match ids, newest first by file modification time."""
    paths = sorted(
        config.OUT_DIR.glob(f"*{_ARF_SUFFIX}"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return [p.name[: -len(_ARF_SUFFIX)] for p in paths]


def load_arf(match_id: str) -> dict:
    """Full ARF document for a match. Raises MatchNotFound if absent."""
    path = _arf_path(match_id)
    if not path.is_file():
        raise MatchNotFound(match_id)
    return _load_cached(str(path), path.stat().st_mtime)


def load_prompt(match_id: str) -> str | None:
    """The Stage-6 LLM prompt text, if it was written alongside the ARF."""
    path = _prompt_path(match_id)
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8")


def save(match_id: str, doc: dict, prompt: str | None = None) -> None:
    """Persist an ARF document (and optional prompt) under the out dir."""
    with open(_arf_path(match_id), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
    if prompt is not None:
        _prompt_path(match_id).write_text(prompt, encoding="utf-8")
    match_index.record(doc.get("metadata", {}).get("matchKey"), match_id)


def find_by_key(key: str) -> str | None:
    """Match id already stored under this matchKey (ARF >= 1.6), or None."""
    return match_index.lookup(key)


def save_report(match_id: str, report: dict) -> None:
    """Cache a coaching report next to the ARF (`<id>.coaching.json`)."""
    _report_path(match_id).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def load_report(match_id: str) -> dict | None:
    """The cached coaching report for a match, or None if not generated yet."""
    path = _report_path(match_id)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def delete(match_id: str) -> None:
    """Remove a match's ARF + prompt + report files. MatchNotFound if absent."""
    path = _arf_path(match_id)
    if not path.is_file():
        raise MatchNotFound(match_id)
    path.unlink()
    _prompt_path(match_id).unlink(missing_ok=True)
    _report_path(match_id).unlink(missing_ok=True)
    _load_cached.cache_clear()  # drop any cached (path, mtime) entry for this id
    match_index.remove(match_id)


def summary(match_id: str) -> dict:
    """Lightweight match summary for list views — metadata only, no snapshots."""
    doc = load_arf(match_id)
    meta = doc.get("metadata", {})
    return {
        "id": match_id,
        "version": doc.get("version"),
        "map": meta.get("map"),
        "date": meta.get("date"),
        "time": meta.get("time"),
        "duration": meta.get("duration"),
        "bracket": meta.get("bracket"),
        "friendlyComp": meta.get("friendlyComp"),
        "enemyComp": meta.get("enemyComp"),
        "winner": meta.get("winner"),
        "players": meta.get("players", []),
        "mistakeCount": len(doc.get("mistakes", [])),
    }
