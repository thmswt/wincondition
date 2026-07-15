"""Comps — the tier-list knowledge base + per-player rollups.

Tier lists (`db/files/tier_lists/*.md`) are the source of truth for *ranking*
(which comp, which tier, what order) — hand-curated Markdown, same role as
`spells.json` for spells. Richer per-row metadata (nickname, description,
tags, structured specs) lives alongside it in
`db/files/tier_lists/comp_meta.json`, keyed by `(bracket, specLabel)` since
`specLabel` is already the natural unique key the SQL schema uses. This
module is a thin cached reader over both — no hardcoded comp tables (mirrors
`spells.py`'s "thin accessor" design).

`db/init/03_comps.sql` is the generated Postgres migration target for the
same data (`db/generate_comp_tiers_sql.py`). By default (`ARENACOACH_STORAGE`
unset or `file`) this module reads the curated files directly, same as
before — no Postgres required. With `ARENACOACH_STORAGE=postgres`, tier-list
reads dispatch to `comps_pg.py` instead, mirroring `store.py`'s file/postgres
backend switch, so a live DB update reaches the running app without a
redeploy and there's exactly one thing to keep in sync per deployment mode.

File naming convention:
    db/files/tier_lists/TBC_PvP_{bracket}_Tier_List.md            default list
    db/files/tier_lists/TBC_PvP_{bracket}_Tier_List_{Class}.md    class-specific list

A class-specific file is optional per class; `list_tiers` falls back to the
default list when one isn't present.

Rollups are *not* stored anywhere — they're computed on request from already-
analyzed matches (`store.list_ids`/`store.summary`), scoped to matches where the
requested player name appears on the friendly team. This is the same
file/postgres-agnostic pattern the rest of Phase 1 uses (`store.py` dispatch).
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from analyzer import classes as classes_mod
from analyzer import replay as analyzer_replay

from . import config, store

TIER_LISTS_DIR = config.REPO_ROOT / "db" / "files" / "tier_lists"
_META_PATH = TIER_LISTS_DIR / "comp_meta.json"

_HEADER_RE = re.compile(r"^#+\s*([SABCD])\s*Tier\s*$", re.IGNORECASE)

# Same backend switch as store.py: file (default, no Postgres needed) or
# postgres (live DB read via comps_pg.py). Read independently here rather
# than sharing store.py's private `_BACKEND`, matching how every other
# dispatch point in this codebase (store.py itself) resolves its own env var.
_PG_BACKEND = os.environ.get("ARENACOACH_STORAGE", "file").strip().lower() in (
    "pg", "postgres", "postgresql")
if _PG_BACKEND:
    from . import comps_pg as _pg
else:
    _pg = None


def _class_from_token(token: str) -> str | None:
    """"Affliction Warlock" -> "WARLOCK"; bare "Hunter" -> "HUNTER".

    Only matches the 9 TBC classes (classes.json's compOrder), not Death
    Knight (present in classes.json for color/letter parity only - TBC has no
    DKs).
    """
    words = token.strip().split()
    if not words:
        return None
    last = words[-1].upper()
    return last if last in classes_mod.comp_order() else None


def _spec_from_token(token: str) -> str:
    """"Subtlety Rogue" -> "Subtlety"; bare "Hunter" -> "Any" (no spec word)."""
    words = token.strip().split()
    return " ".join(words[:-1]) if len(words) > 1 else "Any"


def _parse_comp_line(line: str) -> dict | None:
    """"Subtlety Rogue + Discipline Priest" -> classes/specs/specLabel/comp
    code, or None if a side doesn't resolve to a known class (skips stray
    text)."""
    sides = [s.strip() for s in line.split("+")]
    classes = []
    for side in sides:
        cls = _class_from_token(side)
        if cls is None:
            return None
        classes.append(cls)
    return {
        "classes": classes,
        "specs": [_spec_from_token(s) for s in sides],
        "specLabel": " + ".join(sides),
        "comp": analyzer_replay.comp_key(classes),
    }


def _default_file(bracket: str) -> Path:
    return TIER_LISTS_DIR / f"TBC_PvP_{bracket}_Tier_List.md"


def _class_file(bracket: str, player_class: str) -> Path:
    return TIER_LISTS_DIR / f"TBC_PvP_{bracket}_Tier_List_{player_class.title()}.md"


@lru_cache(maxsize=32)
def _parse_cached(path_str: str, mtime: float) -> list[dict]:
    tier = None
    rank = 0
    entries: list[dict] = []
    for raw in Path(path_str).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        header = _HEADER_RE.match(line)
        if header:
            tier = header.group(1).upper()
            rank = 0
            continue
        if line.startswith("#"):
            continue  # a differently-shaped header (e.g. role headers) - ignore
        if tier is None:
            continue
        parsed = _parse_comp_line(line)
        if parsed is None:
            continue
        rank += 1
        entries.append({**parsed, "tier": tier, "rank": rank})
    return entries


@lru_cache(maxsize=4)
def _load_meta_cached(path_str: str, mtime: float) -> dict[tuple[str, str], dict]:
    """`(bracket, specLabel) -> {"nickname", "description", "tags"}`, from
    `comp_meta.json`. Missing/malformed file -> empty dict (metadata is
    additive; a partially-curated file never breaks tier-list loading)."""
    try:
        records = json.loads(Path(path_str).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[tuple[str, str], dict] = {}
    for r in records:
        key = (r.get("bracket"), r.get("specLabel"))
        if key[0] and key[1]:
            out[key] = {
                "nickname": r.get("nickname"),
                "description": r.get("description") or "",
                "tags": list(r.get("tags") or []),
            }
    return out


def _load_meta() -> dict[tuple[str, str], dict]:
    if not _META_PATH.is_file():
        return {}
    return _load_meta_cached(str(_META_PATH), _META_PATH.stat().st_mtime)


_META_DEFAULTS = {"nickname": None, "description": "", "tags": []}


def _load(path: Path, bracket: str) -> list[dict]:
    if not path.is_file():
        return []
    meta = _load_meta()
    entries = _parse_cached(str(path), path.stat().st_mtime)
    return [{**e, **meta.get((bracket, e["specLabel"]), _META_DEFAULTS)}
            for e in entries]


def list_tiers(bracket: str, player_class: str | None = None) -> tuple[str, list[dict]]:
    """Tier entries for a bracket. With `player_class`, prefers that class's
    tier list and falls back to the default one when no such file exists.

    Returns (scope, entries) where scope is "default" or the class name used.
    """
    if _pg:
        return _pg.list_tiers(bracket, player_class)
    if player_class:
        class_entries = _load(_class_file(bracket, player_class), bracket)
        if class_entries:
            return player_class.upper(), class_entries
    return "default", _load(_default_file(bracket), bracket)


def _short_name(name: str) -> str:
    return name.split("-", 1)[0]


def _friendly_player(summary: dict, target: str) -> dict | None:
    return next(
        (p for p in summary.get("players", [])
         if p.get("team") == "friendly"
         and _short_name(p.get("name") or "").lower() == target),
        None,
    )


def player_profile(player: str, user_id: str) -> tuple[bool, str | None, str | None]:
    """Whether `player` is a friendly-team player in any of `user_id`'s
    analyzed matches, their most-common observed class, and their
    most-common observed realm (`player.server`, ARF >= 1.7 - null if every
    match was same-realm and never carried a realm suffix) - all across all
    brackets. Scoped to the requesting user's own matches only - a stranger's
    typed-in name must never scan another user's private match data."""
    target = _short_name(player).strip().lower()
    if not target:
        return False, None, None
    found = False
    classes: Counter = Counter()
    realms: Counter = Counter()
    for match_id in store.list_ids(user_id):
        me = _friendly_player(store.summary(match_id, user_id), target)
        if me is None:
            continue
        found = True
        if me.get("class"):
            classes[me["class"]] += 1
        if me.get("server"):
            realms[me["server"]] += 1
    inferred_class = classes.most_common(1)[0][0] if classes else None
    inferred_realm = realms.most_common(1)[0][0] if realms else None
    return found, inferred_class, inferred_realm


def player_rollups(player: str, bracket: str, user_id: str) -> dict[str, dict]:
    """comp code -> {"wins", "losses"}, tallied only from `user_id`'s own
    matches in `bracket` where `player` is a friendly-team player. Empty if
    there are none.

    Note: comp codes are class-only (the analyzer doesn't detect specs), so two
    tier-list rows that share a class pair but differ by spec (e.g. Rogue/Disc
    Priest vs Rogue/Shadow Priest are both "RP") will show identical rollups —
    an inherent data-granularity limit, not a bug.
    """
    target = _short_name(player).strip().lower()
    rollups: dict[str, dict] = {}
    if not target:
        return rollups
    for match_id in store.list_ids(user_id):
        s = store.summary(match_id, user_id)
        if s.get("bracket") != bracket:
            continue
        if _friendly_player(s, target) is None:
            continue
        comp = s.get("friendlyComp")
        if not comp:
            continue
        bucket = rollups.setdefault(comp, {"wins": 0, "losses": 0})
        winner = str(s.get("winner") or "").lower()
        if winner == "friendly":
            bucket["wins"] += 1
        elif winner == "enemy":
            bucket["losses"] += 1
    return rollups
