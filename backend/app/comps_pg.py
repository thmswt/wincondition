"""Postgres-backed comp tier-list reader (Phase 2).

Implements the same `list_tiers(bracket, player_class=None) -> (scope, entries)`
contract as `comps.py`'s file-backed version, but reads `comp_tier_lists`
instead of `db/files/tier_lists/*.md` + `comp_meta.json`. Selected by
`comps.py` when `WINCONDITION_STORAGE=postgres`, mirroring `store.py`'s
file/postgres switch for matches — same entry shape either way, so nothing
downstream (the `/comps` router, the frontend) needs to know which backend
answered.
"""

from __future__ import annotations

from psycopg.rows import dict_row

from .db import connection

_COLUMNS = ("comp_code, spec_label, classes, specs, tier, rank, "
            "nickname, description, tags")

# Tier text isn't alphabetically sorted (S > A > B > C > D), so the query
# needs an explicit rank rather than ORDER BY tier.
_TIER_ORDER = "CASE tier WHEN 'S' THEN 0 WHEN 'A' THEN 1 WHEN 'B' THEN 2 " \
              "WHEN 'C' THEN 3 WHEN 'D' THEN 4 ELSE 5 END"


def _rows(bracket: str, scope: str) -> list[dict]:
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"SELECT {_COLUMNS} FROM comp_tier_lists "
            f"WHERE bracket = %s AND scope = %s ORDER BY {_TIER_ORDER}, rank",
            (bracket, scope),
        )
        return cur.fetchall()


def _to_entry(row: dict) -> dict:
    return {
        "classes": list(row["classes"] or []),
        "specs": list(row["specs"] or []),
        "specLabel": row["spec_label"],
        "comp": row["comp_code"],
        "tier": row["tier"],
        "rank": row["rank"],
        "nickname": row["nickname"],
        "description": row["description"] or "",
        "tags": list(row["tags"] or []),
    }


def list_tiers(bracket: str, player_class: str | None = None) -> tuple[str, list[dict]]:
    """Same contract as `comps.list_tiers`: (scope, entries), preferring a
    class-specific scope when rows exist for it, else "default"."""
    if player_class:
        class_rows = _rows(bracket, player_class.upper())
        if class_rows:
            return player_class.upper(), [_to_entry(r) for r in class_rows]
    return "default", [_to_entry(r) for r in _rows(bracket, "default")]
