"""Phase 2 storage layer — Postgres + TimescaleDB + pgvector.

The database is brought up via the repo-root `docker-compose.yml`; its schema
lives in `db/init/*.sql`. This package is the Python side: a connection helper
(`connection.py`) and the ARF -> DB loader (`load_arf.py`).

The ARF document stays the contract (ARCHITECTURE.md): the loader only *writes*
what the analyzer already produced; it never re-derives combat facts.
"""
