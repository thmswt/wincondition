"""Database connection wiring for the Phase 2 storage layer.

A single DSN points at the one Postgres instance that hosts all three engines
(TimescaleDB + pgvector are extensions on it). Resolved from the environment so
the same code runs against the docker-compose DB in dev and a managed Postgres in
prod. The default matches docker-compose.yml's defaults, so a fresh
`docker compose up -d` works with no extra config.
"""

from __future__ import annotations

import os

import psycopg

# Default credentials/host mirror docker-compose.yml + .env.example.
DEFAULT_DSN = "postgresql://arenacoach:arenacoach@localhost:5432/arenacoach"


def dsn() -> str:
    """The Postgres DSN, from ARENACOACH_DATABASE_URL or the compose default."""
    return os.environ.get("ARENACOACH_DATABASE_URL", DEFAULT_DSN)


def connect() -> psycopg.Connection:
    """Open a new psycopg connection. Caller manages the transaction/close.

    Use as a context manager: `with connect() as conn: ...` commits on success
    and rolls back on exception.
    """
    return psycopg.connect(dsn())
