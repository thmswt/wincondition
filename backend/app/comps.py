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
same data (`db/generate_comp_tiers_sql.py`). By default (`WINCONDITION_STORAGE`
unset or `file`) this module reads the curated files directly, same as
before — no Postgres required. With `WINCONDITION_STORAGE=postgres`, tier-list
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

from . import config
from .db import connection

TIER_LISTS_DIR = config.REPO_ROOT / "db" / "files" / "tier_lists"
_META_PATH = TIER_LISTS_DIR / "comp_meta.json"

_HEADER_RE = re.compile(r"^#+\s*([SABCD])\s*Tier\s*$", re.IGNORECASE)

# Same backend switch as store.py: file (default, no Postgres needed) or
# postgres (live DB read via comps_pg.py). Read independently here rather
# than sharing store.py's private `_BACKEND`, matching how every other
# dispatch point in this codebase (store.py itself) resolves its own env var.
_PG_BACKEND = os.environ.get("WINCONDITION_STORAGE", "file").strip().lower() in (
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


def _claimed_guids(user_id: str) -> list[str]:
    """All of `user_id`'s claimed character GUIDs (every alt) - see
    `claimed_characters` (db/init/12_character_claims.sql) and
    `routers/characters.py`. Claiming is Postgres-only (same as
    users/api_keys - see backend/app/auth.py, which has no file-storage
    fallback either), so this - and therefore `player_profile`/
    `player_rollups` - only finds anything under `WINCONDITION_STORAGE=postgres`."""
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT player_guid FROM claimed_characters WHERE user_id = %s", (user_id,))
        return [row[0] for row in cur.fetchall()]


def _active_character_guid(user_id: str) -> str | None:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT cc.player_guid FROM users u
            JOIN claimed_characters cc ON cc.id = u.active_claimed_character_id
            WHERE u.id = %s
            """,
            (user_id,),
        )
        row = cur.fetchone()
    return row[0] if row else None


def player_profile(user_id: str) -> tuple[bool, str | None, str | None]:
    """Whether `user_id` has any claimed character appearing as a friendly-
    team player in any of their own analyzed matches, that player's class
    (the *active* claimed character's, falling back to a majority vote across
    all claimed alts if the active one's class is unknown), and their
    most-common observed realm (`player.server`, ARF >= 1.7 - null if every
    match was same-realm and never carried a realm suffix) - all across all
    brackets. Matching is exact-GUID (via `claimed_characters`), not name
    matching - see this module's docstring / db/init/12_character_claims.sql
    for why the old free-text version was unsafe."""
    guids = _claimed_guids(user_id)
    if not guids:
        return False, None, None

    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT mp.player_guid, mp.class, mp.server
              FROM match_players mp JOIN matches m ON m.id = mp.match_id
             WHERE m.user_id = %s AND mp.team = 'friendly' AND mp.player_guid = ANY(%s)
            """,
            (user_id, guids),
        )
        rows = cur.fetchall()
    if not rows:
        return False, None, None

    active_guid = _active_character_guid(user_id)
    classes: Counter = Counter()
    active_classes: Counter = Counter()
    realms: Counter = Counter()
    for guid, cls, realm in rows:
        if cls:
            classes[cls] += 1
            if guid == active_guid:
                active_classes[cls] += 1
        if realm:
            realms[realm] += 1
    inferred_class = (
        active_classes.most_common(1)[0][0] if active_classes
        else classes.most_common(1)[0][0] if classes else None
    )
    inferred_realm = realms.most_common(1)[0][0] if realms else None
    return True, inferred_class, inferred_realm


def player_rollups(bracket: str, user_id: str) -> dict[str, dict]:
    """comp code -> {"wins", "losses"}, tallied from `user_id`'s own matches
    in `bracket` where any claimed character is a friendly-team player
    (union across all alts - matches aren't filtered to a single "active"
    character, by design). Empty if the user has no claimed characters or no
    matches feature one of them.

    Note: comp codes are class-only (the analyzer doesn't detect specs), so two
    tier-list rows that share a class pair but differ by spec (e.g. Rogue/Disc
    Priest vs Rogue/Shadow Priest are both "RP") will show identical rollups —
    an inherent data-granularity limit, not a bug.
    """
    guids = _claimed_guids(user_id)
    rollups: dict[str, dict] = {}
    if not guids:
        return rollups

    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT m.id, m.friendly_comp, m.winner
              FROM match_players mp JOIN matches m ON m.id = mp.match_id
             WHERE m.user_id = %s AND m.bracket = %s
               AND mp.team = 'friendly' AND mp.player_guid = ANY(%s)
            """,
            (user_id, bracket, guids),
        )
        rows = cur.fetchall()

    for _match_id, comp, winner in rows:
        if not comp:
            continue
        bucket = rollups.setdefault(comp, {"wins": 0, "losses": 0})
        winner = str(winner or "").lower()
        if winner == "friendly":
            bucket["wins"] += 1
        elif winner == "enemy":
            bucket["losses"] += 1
    return rollups
