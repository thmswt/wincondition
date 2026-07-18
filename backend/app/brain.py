"""Matchup guides — the Brain knowledge base (Phase 2), with CRUD.

Curated TBC matchup guides keyed by (bracket, friendly comp, enemy comp). Stored
in Postgres `kb_documents` (doc_type='matchup_guide') when
WINCONDITION_STORAGE=postgres, else a JSON file (`out/brain_guides.json`) for the
file backend — mirroring the matches repository's file/pg split.

Embeddings (vector RAG retrieval) are intentionally deferred: these are
structured, human-editable documents for now. The `embedding` column stays NULL,
ready for a later pass that vectorizes `content` to fill
`coachingContext.matchupKnowledge`.

Guide shape (API):
    {id, bracket, friendlyComp, enemyComp, title, difficulty, winCondition,
     content, updatedAt}
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from pathlib import Path

from . import config

DOC_TYPE = "matchup_guide"


class GuideNotFound(Exception):
    """Raised when no guide exists for the requested id."""


def _use_pg() -> bool:
    return os.environ.get("WINCONDITION_STORAGE", "file").strip().lower() in (
        "pg", "postgres", "postgresql")


def _key(bracket: str, friendly: str, enemy: str) -> str:
    return f"{bracket}|{friendly}|{enemy}".lower()


# Structured list fields (mirror the addon's matchup data: ordered kill targets
# plus danger/opener/notes bullet lists).
_LIST_FIELDS = ("killOrder", "dangers", "opener", "notes")


def _as_list(v) -> list[str]:
    """Coerce an array (or newline string) to a clean list of strings."""
    if v is None:
        return []
    if isinstance(v, str):
        return [s.strip() for s in v.splitlines() if s.strip()]
    return [str(x).strip() for x in v if str(x).strip()]


def _normalize(data: dict) -> dict:
    """Coerce an input payload to the stored guide fields (sans id/updatedAt)."""
    friendly = (data.get("friendlyComp") or "ANY").strip()
    enemy = (data.get("enemyComp") or "").strip()
    g = {
        "bracket": (data.get("bracket") or "2v2").strip(),
        "friendlyComp": friendly,
        "enemyComp": enemy,
        "title": (data.get("title") or f"{friendly} vs {enemy}").strip(),
        "difficulty": (data.get("difficulty") or "").strip(),
        "winCondition": (data.get("winCondition") or "").strip(),
    }
    for f in _LIST_FIELDS:
        g[f] = _as_list(data.get(f))
    return g


def _meta(g: dict) -> dict:
    """The non-column guide fields stored in kb_documents.metadata / the JSON."""
    return {k: g[k] for k in ("difficulty", "winCondition", *_LIST_FIELDS)}


def _render_content(g: dict) -> str:
    """Flatten the structured guide to Markdown for the `content` column (kept
    populated for a future embedding/RAG pass; not exposed as an editable field)."""
    parts: list[str] = []
    if g["winCondition"]:
        parts.append("**Win condition:** " + g["winCondition"])
    if g["killOrder"]:
        parts.append("**Kill order:** " + " → ".join(g["killOrder"]))
    for key, label in (("dangers", "Dangers"), ("opener", "Opener"),
                       ("notes", "Notes")):
        if g[key]:
            parts.append(f"**{label}:**\n" + "\n".join(f"- {x}" for x in g[key]))
    return "\n\n".join(parts)


def _matches(g: dict, bracket: str | None, friendly: str | None,
             enemy: str | None) -> bool:
    return ((not bracket or g["bracket"] == bracket)
            and (not friendly or g["friendlyComp"] == friendly)
            and (not enemy or g["enemyComp"] == enemy))


# ===========================================================================
# Postgres backend (kb_documents)
# ===========================================================================

def _pg_row_to_guide(row) -> dict:
    meta = row["metadata"] or {}
    g = {
        "id": str(row["id"]),
        "bracket": row["bracket"],
        "friendlyComp": row["friendly_comp"],
        "enemyComp": row["enemy_comp"],
        "title": row["title"],
        "difficulty": meta.get("difficulty", ""),
        "winCondition": meta.get("winCondition", ""),
        "updatedAt": row["created_at"].isoformat() if row["created_at"] else None,
    }
    for f in _LIST_FIELDS:
        g[f] = meta.get(f, [])
    return g


def _pg_list(bracket, friendly, enemy) -> list[dict]:
    from psycopg.rows import dict_row
    from .db import connection
    clauses = ["doc_type = %s"]
    params: list = [DOC_TYPE]
    if bracket:
        clauses.append("bracket = %s"); params.append(bracket)
    if friendly:
        clauses.append("friendly_comp = %s"); params.append(friendly)
    if enemy:
        clauses.append("enemy_comp = %s"); params.append(enemy)
    sql = (
        "SELECT id, title, content, bracket, friendly_comp, enemy_comp, "
        "metadata, created_at FROM kb_documents WHERE " + " AND ".join(clauses) +
        " ORDER BY bracket, friendly_comp, enemy_comp"
    )
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [_pg_row_to_guide(r) for r in cur.fetchall()]


def _pg_get(gid: str) -> dict:
    from psycopg.rows import dict_row
    from .db import connection
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, title, content, bracket, friendly_comp, enemy_comp, "
            "metadata, created_at FROM kb_documents "
            "WHERE id = %s AND doc_type = %s",
            (_as_int(gid), DOC_TYPE),
        )
        row = cur.fetchone()
    if row is None:
        raise GuideNotFound(gid)
    return _pg_row_to_guide(row)


def _pg_create(g: dict) -> dict:
    from psycopg.types.json import Jsonb
    from .db import connection
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_documents (doc_type, title, content, bracket, "
            "friendly_comp, enemy_comp, metadata) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (DOC_TYPE, g["title"], _render_content(g), g["bracket"],
             g["friendlyComp"], g["enemyComp"], Jsonb(_meta(g))),
        )
        gid = cur.fetchone()[0]
    return _pg_get(str(gid))


def _pg_update(gid: str, g: dict) -> dict:
    from psycopg.types.json import Jsonb
    from .db import connection
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_documents SET title=%s, content=%s, bracket=%s, "
            "friendly_comp=%s, enemy_comp=%s, metadata=%s, created_at=now() "
            "WHERE id=%s AND doc_type=%s",
            (g["title"], _render_content(g), g["bracket"], g["friendlyComp"],
             g["enemyComp"], Jsonb(_meta(g)), _as_int(gid), DOC_TYPE),
        )
        if cur.rowcount == 0:
            raise GuideNotFound(gid)
    return _pg_get(gid)


def _pg_delete(gid: str) -> None:
    from .db import connection
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM kb_documents WHERE id=%s AND doc_type=%s",
                    (_as_int(gid), DOC_TYPE))
        if cur.rowcount == 0:
            raise GuideNotFound(gid)


def _pg_find_id(bracket, friendly, enemy) -> str | None:
    from .db import connection
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM kb_documents WHERE doc_type=%s AND bracket=%s "
            "AND friendly_comp=%s AND enemy_comp=%s",
            (DOC_TYPE, bracket, friendly, enemy),
        )
        row = cur.fetchone()
    return str(row[0]) if row else None


def _as_int(gid: str):
    try:
        return int(gid)
    except (TypeError, ValueError):
        raise GuideNotFound(gid)


# ===========================================================================
# File backend (out/brain_guides.json)
# ===========================================================================

def _file_path() -> Path:
    return config.OUT_DIR / "brain_guides.json"


def _file_load() -> dict:
    path = _file_path()
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _file_save(store: dict) -> None:
    _file_path().write_text(
        json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")


def _file_list(bracket, friendly, enemy) -> list[dict]:
    guides = [g for g in _file_load().values()
              if _matches(g, bracket, friendly, enemy)]
    guides.sort(key=lambda g: (g["bracket"], g["friendlyComp"], g["enemyComp"]))
    return guides


def _file_get(gid: str) -> dict:
    g = _file_load().get(gid)
    if g is None:
        raise GuideNotFound(gid)
    return g


def _file_put(gid: str, g: dict) -> dict:
    store = _file_load()
    g = {"id": gid, **g, "updatedAt": datetime.now().isoformat(timespec="seconds")}
    store[gid] = g
    _file_save(store)
    return g


def _file_delete(gid: str) -> None:
    store = _file_load()
    if gid not in store:
        raise GuideNotFound(gid)
    del store[gid]
    _file_save(store)


# ===========================================================================
# Public dispatch
# ===========================================================================

def list_guides(bracket: str | None = None, friendly: str | None = None,
                enemy: str | None = None) -> list[dict]:
    return (_pg_list if _use_pg() else _file_list)(bracket, friendly, enemy)


def get_guide(gid: str) -> dict:
    return (_pg_get if _use_pg() else _file_get)(gid)


def create_guide(data: dict) -> dict:
    g = _normalize(data)
    if _use_pg():
        return _pg_create(g)
    return _file_put(uuid.uuid4().hex[:12], g)


def update_guide(gid: str, data: dict) -> dict:
    g = _normalize(data)
    if _use_pg():
        return _pg_update(gid, g)
    _file_get(gid)  # raise if missing
    return _file_put(gid, g)


def delete_guide(gid: str) -> None:
    (_pg_delete if _use_pg() else _file_delete)(gid)


def upsert_by_key(data: dict) -> dict:
    """Create or replace by (bracket, friendly, enemy) — used by the seeder."""
    g = _normalize(data)
    if _use_pg():
        existing = _pg_find_id(g["bracket"], g["friendlyComp"], g["enemyComp"])
        return _pg_update(existing, g) if existing else _pg_create(g)
    gid = _key(g["bracket"], g["friendlyComp"], g["enemyComp"])
    return _file_put(gid, g)


def guide_for_match(bracket: str | None, friendly: str | None,
                    enemy: str | None) -> dict | None:
    """Resolve the best matchup guide for a live match.

    Fallback chain mirrors the addon's `StrategyDB:Lookup`: the specific
    friendly-vs-enemy guide first, falling back to the enemy-only "ANY"
    (comp-agnostic) guide, else nothing.
    """
    if not bracket or not enemy:
        return None
    by_friendly = {g["friendlyComp"]: g for g in list_guides(bracket=bracket, enemy=enemy)}
    return by_friendly.get(friendly) or by_friendly.get("ANY")


def matchup_knowledge_for(bracket: str | None, friendly: str | None,
                          enemy: str | None) -> list[dict]:
    """`matchupKnowledge` entries for the Stage-6 prompt: the resolved comp
    matchup guide (if any) as a structured excerpt. Exact-match lookup only —
    embedding-based semantic retrieval is still deferred (see db/README.md)."""
    g = guide_for_match(bracket, friendly, enemy)
    if g is None:
        return []
    return [{k: g[k] for k in
             ("title", "difficulty", "winCondition", "killOrder", "dangers",
              "opener", "notes")}]
