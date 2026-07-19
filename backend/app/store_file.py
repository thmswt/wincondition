"""File-backed match repository (Phase 1).

ARF documents live as `<out>/<id>.arf.json` with their LLM prompt alongside as
`<id>.prompt.txt`. The match id is simply the filename stem. This is the only
module that touches the filesystem for match data; the Postgres backend
(`store_pg.py`) implements the same surface and `store.py` picks between them.

Reads are cached by (path, mtime) so repeatedly serving the same large ARF (the
sample has 1,553 snapshots) doesn't re-parse JSON every request.

**Dev/offline-only. Never multi-tenant** — every function below accepts the
same `user_id` parameter `store_pg.py`'s versions enforce, purely so
`store.py` stays a bare passthrough regardless of backend; here it's simply
ignored (every match is visible regardless of who's asking). Hosted
deployment always runs `WINCONDITION_STORAGE=postgres`.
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


def _annotation_path(match_id: str) -> Path:
    return config.OUT_DIR / f"{match_id}.notes.json"


_DEFAULT_ANNOTATION = {"flagged": False, "notes": ""}


def valid_id(match_id: str) -> bool:
    """Guard against path traversal — ids are filename stems, nothing else."""
    return bool(_ID_RE.match(match_id)) and ".." not in match_id


@lru_cache(maxsize=64)
def _load_cached(path_str: str, mtime: float) -> dict:
    # mtime is part of the cache key so edits/overwrites invalidate the entry.
    with open(path_str, encoding="utf-8") as fh:
        return json.load(fh)


def list_ids(user_id: str) -> list[str]:
    """All known match ids, newest first by file modification time."""
    paths = sorted(
        config.OUT_DIR.glob(f"*{_ARF_SUFFIX}"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return [p.name[: -len(_ARF_SUFFIX)] for p in paths]


def list_unenriched_ids(user_id: str, limit: int) -> list[str]:
    """Newest `limit` match ids still missing ArenaAnalytics enrichment
    (metadata.matchType is None) — used by ingest.py's backfill pass. File
    mode is dev-only/single-tenant, so a full metadata scan is fine."""
    out: list[str] = []
    for match_id in list_ids(user_id):
        if len(out) >= limit:
            break
        if load_arf(match_id, user_id).get("metadata", {}).get("matchType") is None:
            out.append(match_id)
    return out


def load_arf(match_id: str, user_id: str) -> dict:
    """Full ARF document for a match. Raises MatchNotFound if absent."""
    path = _arf_path(match_id)
    if not path.is_file():
        raise MatchNotFound(match_id)
    return _load_cached(str(path), path.stat().st_mtime)


def load_replay(
    match_id: str, user_id: str,
    t_from: float | None = None, t_to: float | None = None
) -> dict:
    """Replay-scrubber payload, optionally windowed to [t_from, t_to] ARF
    seconds (mirrors store_pg.py's Timescale-backed version). The file backend
    already holds the whole cached ARF in memory, so the window is just a
    Python-side filter here rather than a pushed-down SQL range."""
    doc = load_arf(match_id, user_id)
    ctx = doc.get("coachingContext") or {}

    def in_range(entry: dict) -> bool:
        t = entry.get("t", 0)
        return (t_from is None or t >= t_from) and (t_to is None or t <= t_to)

    return {
        "version": doc.get("version"),
        "metadata": doc.get("metadata", {}),
        "stateSnapshots": [s for s in doc.get("stateSnapshots", []) if in_range(s)],
        "arenaEvents": [e for e in doc.get("arenaEvents", []) if in_range(e)],
        "castTimeline": [c for c in doc.get("castTimeline", []) if in_range(c)],
        "cooldownTimeline": [c for c in ctx.get("cooldownTimeline", []) if in_range(c)],
        "purgeTimeline": [p for p in ctx.get("purgeTimeline", []) if in_range(p)],
    }


def load_prompt(match_id: str, user_id: str) -> str | None:
    """The Stage-6 LLM prompt text, if it was written alongside the ARF."""
    path = _prompt_path(match_id)
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8")


def save(match_id: str, doc: dict, user_id: str, prompt: str | None = None) -> None:
    """Persist an ARF document (and optional prompt) under the out dir."""
    with open(_arf_path(match_id), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
    if prompt is not None:
        _prompt_path(match_id).write_text(prompt, encoding="utf-8")
    match_index.record(doc.get("metadata", {}).get("matchKey"), match_id)


def find_by_key(key: str, user_id: str) -> str | None:
    """Match id already stored under this matchKey (ARF >= 1.6), or None."""
    return match_index.lookup(key)


def save_report(match_id: str, user_id: str, report: dict) -> None:
    """Cache a coaching report next to the ARF (`<id>.coaching.json`)."""
    _report_path(match_id).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def load_report(match_id: str, user_id: str) -> dict | None:
    """The cached coaching report for a match, or None if not generated yet."""
    path = _report_path(match_id)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def delete(match_id: str, user_id: str) -> None:
    """Remove a match's ARF + prompt + report files. MatchNotFound if absent."""
    path = _arf_path(match_id)
    if not path.is_file():
        raise MatchNotFound(match_id)
    path.unlink()
    _prompt_path(match_id).unlink(missing_ok=True)
    _report_path(match_id).unlink(missing_ok=True)
    _annotation_path(match_id).unlink(missing_ok=True)
    _load_cached.cache_clear()  # drop any cached (path, mtime) entry for this id
    match_index.remove(match_id)


def load_annotation(match_id: str, user_id: str) -> dict:
    """The user's review flag/notes for a match — not ARF-derived, so kept in
    a sidecar file (`<id>.notes.json`) untouched by re-analysis/re-ingest.
    MatchNotFound if the match itself doesn't exist (mirrors store_pg.py)."""
    if not _arf_path(match_id).is_file():
        raise MatchNotFound(match_id)
    path = _annotation_path(match_id)
    if not path.is_file():
        return dict(_DEFAULT_ANNOTATION)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(_DEFAULT_ANNOTATION)
    return {**_DEFAULT_ANNOTATION, **data}


def save_annotation(
    match_id: str, user_id: str, flagged: bool | None, notes: str | None
) -> dict:
    """Merge-update the review flag/notes for a match. Unset fields keep their
    current value."""
    current = load_annotation(match_id, user_id)  # also validates the match exists
    if flagged is not None:
        current["flagged"] = flagged
    if notes is not None:
        current["notes"] = notes
    _annotation_path(match_id).write_text(
        json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return current


def summary(match_id: str, user_id: str) -> dict:
    """Lightweight match summary for list views — metadata only, no snapshots."""
    doc = load_arf(match_id, user_id)
    meta = doc.get("metadata", {})
    ann = load_annotation(match_id, user_id)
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
        "flagged": ann["flagged"],
        "notes": ann["notes"],
        "matchType": meta.get("matchType"),
        "mmr": meta.get("mmr"),
        "enemyMmr": meta.get("enemyMmr"),
        "rating": meta.get("rating"),
        "ratingDelta": meta.get("ratingDelta"),
    }


def _played_sort_key(s: dict) -> str:
    # "YYYY-MM-DDTHH:MM", sortable lexically the same as chronologically. A
    # match with no parseable date sorts first ascending / last descending
    # below, matching store_pg.py's NULLS LAST for the same query.
    if not s.get("date"):
        return ""
    return f"{s['date']}T{s.get('time') or '00:00'}"


def list_summaries(user_id: str, limit: int | None = None) -> list[dict]:
    """Every (or the newest `limit`) match summaries, newest first by the
    match's own date/time (metadata.date/time) — not file mtime/upload
    order, which can differ a lot from play order (a batch-uploaded log, or
    a match re-ingested later). Unlike list_ids()'s mtime ordering, this
    needs every file's metadata to sort correctly, so a `limit`-ed call
    still reads the whole match list here — same accepted full-scan
    tradeoff as stats() below on this backend."""
    summaries = [summary(mid, user_id) for mid in list_ids(user_id)]
    summaries.sort(key=_played_sort_key, reverse=True)
    if limit is not None:
        summaries = summaries[:limit]
    return summaries


def stats(user_id: str) -> dict:
    """Dashboard aggregate: match count, win/loss/unknown, avg mistakes/game.

    No index to push this down to on the file backend (each match is its own
    JSON file), so this is a full scan — same cost `summary()` already pays
    per match today, just without shipping every match to the client to
    reduce there. See store_pg.stats() for the Postgres fast path.
    """
    total = wins = losses = unknown = 0
    mistake_sum = 0
    for match_id in list_ids(user_id):
        s = summary(match_id, user_id)
        total += 1
        mistake_sum += s.get("mistakeCount") or 0
        winner = str(s.get("winner") or "").lower()
        if winner == "friendly":
            wins += 1
        elif winner == "enemy":
            losses += 1
        else:
            unknown += 1
    return {
        "total": total,
        "wins": wins,
        "losses": losses,
        "unknown": unknown,
        "winRate": wins / total if total else 0.0,
        "avgMistakes": mistake_sum / total if total else 0.0,
    }
