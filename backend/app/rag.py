"""Semantic search over kb_documents (Phase 2 RAG).

Wraps `embeddings.embed_one(query, input_type="query")` + a pgvector
cosine-distance search against `kb_documents.embedding`
(`db/init/02_schema.sql`, HNSW-indexed). This is the single retrieval
function used by both `GET /brain/search` and Coach Chat
(`backend/app/chat.py`), so improving retrieval quality only ever needs
changing it in one place.

Requires Postgres + a populated `embedding` column (`db/embed_kb.py`) +
`VOYAGE_API_KEY` (to embed the query itself). `available()` lets callers
show a clean "not configured" state instead of an error.
"""

from __future__ import annotations

from pgvector.psycopg import register_vector

from . import embeddings
from .db import connection


def available() -> bool:
    return embeddings.available()


def search(query: str, k: int = 6, doc_type: str | None = None,
          bracket: str | None = None) -> list[dict]:
    """Top-`k` kb_documents rows by cosine similarity to `query`, closest
    first. Returns `[]` for a blank query or when embeddings aren't
    configured — callers that need to distinguish "not configured" from
    "genuinely no results" should check `available()` first."""
    if not query or not query.strip() or not embeddings.available():
        return []

    vec = embeddings.embed_one(query, input_type="query")

    clauses = ["embedding IS NOT NULL"]
    params: list = []
    if doc_type:
        clauses.append("doc_type = %s")
        params.append(doc_type)
    if bracket:
        clauses.append("bracket = %s")
        params.append(bracket)
    where = " AND ".join(clauses)

    with connection.connect() as conn:
        register_vector(conn)
        with conn.cursor() as cur:
            # Explicit ::vector cast: unlike `UPDATE ... SET embedding = %s`
            # (embed_kb.py), where the target column gives Postgres a type to
            # bind the parameter to, this is a bare comparison expression
            # with no such context - without the cast, Postgres infers the
            # Python list parameter as double precision[] and <=> against
            # `vector` doesn't exist for that type.
            cur.execute(
                f"SELECT id, doc_type, title, content, bracket, friendly_comp, "
                f"enemy_comp, metadata, embedding <=> %s::vector AS distance "
                f"FROM kb_documents WHERE {where} "
                f"ORDER BY distance LIMIT %s",
                (vec, *params, k),
            )
            rows = cur.fetchall()

    return [
        {"id": r[0], "docType": r[1], "title": r[2], "content": r[3],
         "bracket": r[4], "friendlyComp": r[5], "enemyComp": r[6],
         "metadata": r[7], "distance": float(r[8])}
        for r in rows
    ]
