"""Backfill embeddings for every kb_documents row (Phase 2 RAG).

Unlike the db/generate_*_sql.py scripts, this doesn't write a seed file —
embeddings come from a live API call, not a local source file, so there's
nothing to check in. Run this against the live DB directly:

    python db/embed_kb.py                 # embed rows with embedding IS NULL
    python db/embed_kb.py --all            # re-embed every row (after
                                            # curated content changed, e.g.
                                            # a re-run of a generate_*_sql.py
                                            # script that updated `content`)

Re-embeds unconditionally rather than tracking a content hash: the entire
kb_documents corpus is small (~130-175 docs, ~100-300k tokens), so even a
full `--all` re-embed costs a fraction of a cent on voyage-4 (first 200M
tokens/account free) — see backend/app/embeddings.py and db/README.md.
Simplicity beats staleness-tracking complexity at this scale.

Needs VOYAGE_API_KEY set (.env / environment) and a reachable Postgres
(WINCONDITION_DATABASE_URL, defaults to the docker-compose instance).
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pgvector.psycopg import register_vector  # noqa: E402

from backend.app import embeddings  # noqa: E402
from backend.app.db import connection  # noqa: E402

# Rows embedded per Voyage call. Small on purpose: a free Voyage account
# with no payment method on file is capped at 3 requests/minute *and* 10K
# tokens/minute (embeddings.py retries on the RPM cap, but a too-large batch
# can blow the TPM cap in a single request no retry schedule fixes) - keeping
# batches small keeps every request comfortably under 10K tokens regardless
# of how long individual kb_documents rows are.
_BATCH = 16


def _rows_to_embed(cur, only_missing: bool) -> list[tuple[int, str]]:
    where = "WHERE embedding IS NULL" if only_missing else ""
    cur.execute(f"SELECT id, content FROM kb_documents {where} ORDER BY id")
    return cur.fetchall()


def main() -> int:
    only_missing = "--all" not in sys.argv[1:]
    if not embeddings.available():
        print("VOYAGE_API_KEY not set - see .env.example", file=sys.stderr)
        return 1

    conn = connection.raw_connect()
    register_vector(conn)
    try:
        with conn.cursor() as cur:
            rows = _rows_to_embed(cur, only_missing)
        if not rows:
            print("nothing to embed" if only_missing
                 else "kb_documents is empty")
            return 0
        print(f"embedding {len(rows)} row(s)"
             f"{' (missing only)' if only_missing else ' (all, --all)'}...")
        # Commit after every batch (not once at the end): the retry-heavy
        # Voyage rate limit means a later batch can fail after several
        # earlier ones succeeded, and a single end-of-run commit would roll
        # all of that back on any exception - wasting the API calls already
        # spent and forcing a full restart instead of a resume.
        done = 0
        for i in range(0, len(rows), _BATCH):
            batch = rows[i:i + _BATCH]
            vectors = embeddings.embed(
                [content for _, content in batch], input_type="document")
            with conn.cursor() as cur:
                for (row_id, _), vec in zip(batch, vectors):
                    cur.execute(
                        "UPDATE kb_documents SET embedding = %s WHERE id = %s",
                        (vec, row_id))
            conn.commit()
            done += len(batch)
            print(f"  {done}/{len(rows)}")
    finally:
        conn.close()
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
