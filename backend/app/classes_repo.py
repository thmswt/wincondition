"""Class/spec lookups for the frontend.

File-backed: a thin wrapper over analyzer/classes.py, the canonical reader of
classes.json (the source of truth). Postgres-backed (`WINCONDITION_STORAGE=
postgres`): queries the `classes`/`specs` tables (db/init/08_wow_classes.sql),
row-mapped back to the same shape - mirrors backend/app/spells_repo.py's
file/pg dispatch exactly.
"""

from __future__ import annotations

import os

from . import config  # noqa: F401  (repo root on sys.path)

from analyzer import classes as classes_mod


def _use_pg() -> bool:
    return os.environ.get("WINCONDITION_STORAGE", "file").strip().lower() in (
        "pg", "postgres", "postgresql")


def _pg_all_classes() -> list[dict]:
    from psycopg.rows import dict_row
    from .db import connection
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, name, comp_letter, color, icon, comp_order FROM classes "
            "ORDER BY comp_order NULLS LAST, id"
        )
        class_rows = cur.fetchall()
        cur.execute(
            "SELECT class_id, slug, name, role, icon FROM specs ORDER BY class_id, name"
        )
        spec_rows = cur.fetchall()

    specs_by_class: dict[str, list[dict]] = {}
    for r in spec_rows:
        specs_by_class.setdefault(r["class_id"], []).append(
            {"id": r["slug"], "name": r["name"], "role": r["role"], "icon": r["icon"]}
        )

    return [
        {
            "id": r["id"],
            "name": r["name"],
            "compLetter": r["comp_letter"],
            "color": r["color"],
            "icon": r["icon"],
            "specs": specs_by_class.get(r["id"], []),
        }
        for r in class_rows
    ]


def _pg_comp_order() -> list[str]:
    from psycopg.rows import dict_row
    from .db import connection
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id FROM classes WHERE comp_order IS NOT NULL ORDER BY comp_order"
        )
        rows = cur.fetchall()
    return [r["id"] for r in rows]


def all_classes() -> list[dict]:
    if _use_pg():
        return _pg_all_classes()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "compLetter": r["compLetter"],
            "color": r["color"],
            "icon": r.get("icon"),
            "specs": r.get("specs") or [],
        }
        for r in classes_mod.all_classes()
    ]


def comp_order() -> list[str]:
    return _pg_comp_order() if _use_pg() else classes_mod.comp_order()
