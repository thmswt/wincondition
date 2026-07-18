"""Spell lookups for the frontend (tooltips).

File-backed: a thin wrapper over analyzer/spells.py, the canonical reader of
spells.json (the source of truth). Postgres-backed (`WINCONDITION_STORAGE=
postgres`): queries the `spells` table (db/init/09_spells.sql), row-mapped
back to the exact spells.json camelCase shape so responses are byte-identical
between backends - the web app never needs to know which one is serving it,
mirroring backend/app/brain.py's file/pg dispatch.
"""

from __future__ import annotations

import os

from . import config  # noqa: F401  (repo root on sys.path)

from analyzer import spells as spells_mod


def _use_pg() -> bool:
    return os.environ.get("WINCONDITION_STORAGE", "file").strip().lower() in (
        "pg", "postgres", "postgresql")


# Maps a spells table column -> the spells.json camelCase field it mirrors.
_PG_COLUMNS = (
    ("wowhead_id", "spellID"), ("name", "name"), ("class_id", "class"),
    ("category", "category"), ("cooldown", "cooldown"),
    ("cast_time", "castTime"), ("gcd", "gcd"), ("gcd_category", "gcdCategory"),
    ("duration", "duration"), ("school", "school"),
    ("dispel_type", "dispelType"), ("mechanic", "mechanic"), ("cost", "cost"),
    ("range", "range"), ("max_targets", "maxTargets"),
    ("aura_proc_chance", "auraProcChance"), ("effects", "effects"),
    ("flags", "flags"), ("icon", "icon"), ("important", "important"),
    ("interrupt", "interrupt"), ("cc", "cc"), ("cc_kind", "ccKind"),
    ("cc_school", "ccSchool"), ("dr_category", "drCategory"),
    ("cooldown_category", "cooldownCategory"), ("offensive", "offensive"),
    ("defensive", "defensive"), ("burst", "burst"), ("immunity", "immunity"),
    ("immunity_scope", "immunityScope"), ("dispel", "dispel"),
    ("trinket", "trinket"), ("cooldown_buff", "cooldownBuff"),
    ("noise", "noise"), ("class_signature", "classSignature"),
    ("curated", "curated"),
    ("description", "description"), ("sources", "sources"),
)
_PG_SELECT_COLUMNS = ", ".join(col for col, _ in _PG_COLUMNS)


def _pg_row_to_record(row: dict) -> dict:
    rec = {json_field: row.get(col) for col, json_field in _PG_COLUMNS}
    # spec_id is never populated today (see db/init/09_spells.sql); spells.json
    # always carries the literal "Any" for an un-spec-gated spell, so mirror it.
    rec["spec"] = "Any"
    return rec


def _pg_by_name(name: str) -> dict | None:
    from psycopg.rows import dict_row
    from .db import connection
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"SELECT {_PG_SELECT_COLUMNS} FROM spells WHERE lower(name) = lower(%s)",
            (name,),
        )
        row = cur.fetchone()
    return _pg_row_to_record(row) if row else None


def _pg_by_id(spell_id: int) -> dict | None:
    from psycopg.rows import dict_row
    from .db import connection
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"SELECT {_PG_SELECT_COLUMNS} FROM spells WHERE wowhead_id = %s",
            (spell_id,),
        )
        row = cur.fetchone()
    return _pg_row_to_record(row) if row else None


def _pg_all_records() -> list[dict]:
    from psycopg.rows import dict_row
    from .db import connection
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT {_PG_SELECT_COLUMNS} FROM spells")
        rows = cur.fetchall()
    return [_pg_row_to_record(r) for r in rows]


def _pg_all_tooltip_records() -> list[dict]:
    return [
        {k: rec.get(k) for k in TOOLTIP_FIELDS}
        for rec in _pg_all_records()
    ]


def all_records() -> list[dict]:
    """Every full spell record (all classification + fact fields), whichever
    backend is active. Used to feed analyzer/spells.py's in-process cache -
    see `sync_analyzer_cache()` - as well as anywhere the full record (not
    just the tooltip subset) is needed."""
    return _pg_all_records() if _use_pg() else spells_mod.all_spells()


def sync_analyzer_cache() -> None:
    """Make analyzer/spells.py (the pipeline's spell accessor) read from
    Postgres instead of reference/spells.json when Postgres is the storage
    backend - the DB is the source of truth for the running web app; the
    JSON file remains the source of truth only for the standalone
    `analyze.py` CLI, which never calls this. Call at backend startup and
    after any write that changes the `spells` table (spell_import.py's
    `upsert`) so the pipeline never analyzes against stale data.

    A no-op in file mode (analyzer already reads the JSON file directly).
    """
    if _use_pg():
        spells_mod.use_records(_pg_all_records())


def upsert(record: dict) -> None:
    """Insert or refresh one spell row from a spells.json-shaped record - the
    live auto-import path (backend/app/spell_import.py). Postgres-only;
    callers gate on `_use_pg()`. File-mode persistence is
    analyzer/spell_store.py's `append_spell()`.

    A spell can already be seeded two ways: by `wowhead_id` (a prior resolved
    fetch) or by `name` alone (a pipeline-only stub with `wowhead_id NULL` -
    e.g. a CURATED_IDS entry never resolved offline). This import may be the
    first time that stub gets a real id, so a plain `ON CONFLICT (wowhead_id)`
    won't match it (NULL never conflicts) and the insert would instead hit the
    `name` unique constraint - Postgres can't target two different unique
    constraints in one ON CONFLICT clause, so look the row up explicitly by
    either key first and UPDATE it if found, INSERT otherwise.
    """
    from .db import connection

    columns = [col for col, _ in _PG_COLUMNS]
    values = [record.get(json_field) for _, json_field in _PG_COLUMNS]
    sid = record.get("spellID")
    name = record.get("name")

    with connection.connect() as conn, conn.cursor() as cur:
        existing_id = None
        if sid is not None:
            cur.execute("SELECT id FROM spells WHERE wowhead_id = %s", (sid,))
            row = cur.fetchone()
            existing_id = row[0] if row else None
        if existing_id is None and name:
            cur.execute("SELECT id FROM spells WHERE name = %s", (name,))
            row = cur.fetchone()
            existing_id = row[0] if row else None

        if existing_id is not None:
            set_clause = ", ".join(f"{col} = %s" for col in columns)
            cur.execute(
                f"UPDATE spells SET {set_clause} WHERE id = %s",
                [*values, existing_id],
            )
        else:
            placeholders = ", ".join(["%s"] * len(columns))
            cur.execute(
                f"INSERT INTO spells ({', '.join(columns)}) VALUES ({placeholders})",
                values,
            )


# Compact fields for the "needs curation" list - just enough to find and
# recognize the spell (Settings page), not the full record.
UNCURATED_FIELDS = ("spellID", "name", "class", "category", "description")


def uncurated_records() -> list[dict]:
    """Spells with curated=False - stub-classified (analyzer/spell_build.py's
    STUB_CLASSIFICATION), auto-imported by a live match and never reviewed by
    a human/LLM since. Surfaced in Settings so that review backlog is
    visible instead of silently accumulating."""
    if _use_pg():
        from psycopg.rows import dict_row
        from .db import connection
        with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(f"SELECT {_PG_SELECT_COLUMNS} FROM spells WHERE curated = FALSE")
            rows = cur.fetchall()
        recs = [_pg_row_to_record(r) for r in rows]
    else:
        recs = [r for r in spells_mod.all_spells() if not r.get("curated", True)]
    recs.sort(key=lambda r: (r.get("name") or "").lower())
    return [{k: r.get(k) for k in UNCURATED_FIELDS} for r in recs]


def by_name(name: str) -> dict | None:
    return _pg_by_name(name) if _use_pg() else spells_mod.spell(name)


def by_id(spell_id: int) -> dict | None:
    return _pg_by_id(spell_id) if _use_pg() else spells_mod.spell_by_id(spell_id)


# Fields the web UI needs for icons + Wowhead-style tooltips. Kept compact so the
# whole DB can be sent to the client once and resolved there (by id / by name).
TOOLTIP_FIELDS = (
    "spellID", "name", "icon", "school", "castTime", "cooldown", "range",
    "duration", "cost", "description", "class", "spec", "cc", "ccKind",
    "drCategory", "dispelType", "trinket",
)


def all_tooltip_records() -> list[dict]:
    if _use_pg():
        return _pg_all_tooltip_records()
    return [
        {k: r.get(k) for k in TOOLTIP_FIELDS}
        for r in spells_mod.all_spells()
    ]
