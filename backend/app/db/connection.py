"""Database connection wiring for the Phase 2 storage layer.

A single DSN points at the one Postgres instance that hosts all three engines
(TimescaleDB + pgvector are extensions on it). Resolved from the environment so
the same code runs against the docker-compose DB in dev and a managed Postgres in
prod. The default matches docker-compose.yml's defaults, so a fresh
`docker compose up -d` works with no extra config.

Connections come from a process-wide pool, not a fresh `psycopg.connect()` per
call: every list-y endpoint (match history, dashboard stats, comps rollups)
calls `connect()` once per row it touches, and opening a physical Postgres
connection (TCP + auth) costs ~10-15ms on its own - measured directly, that
was ~70% of a 73-match history load's ~1.3s total. Pooling cuts that to
sub-millisecond reuse per call.
"""

from __future__ import annotations

import atexit
import os

import psycopg
from psycopg_pool import ConnectionPool

# Default credentials/host mirror docker-compose.yml + .env.example.
# 127.0.0.1, not localhost: on some Windows/Docker Desktop setups localhost
# resolves IPv6-first and psycopg_pool's async connect polling hangs forever
# on that (SSL_STARTUP never completes) even though a plain blocking
# psycopg.connect() to the same host succeeds fine.
DEFAULT_DSN = "postgresql://wincondition:wincondition@127.0.0.1:5432/wincondition"


def dsn() -> str:
    """The Postgres DSN, from WINCONDITION_DATABASE_URL or the compose default."""
    return os.environ.get("WINCONDITION_DATABASE_URL", DEFAULT_DSN)


_pool: ConnectionPool | None = None


def _get_pool() -> ConnectionPool:
    # Lazy: created on first real use, not at import time, so importing this
    # module (e.g. transitively, in file-backend mode where no DB is
    # configured at all) never tries to reach Postgres.
    global _pool
    if _pool is None:
        _pool = ConnectionPool(dsn(), min_size=1, max_size=10)
        atexit.register(_pool.close)
    return _pool


def connect():
    """Checked-out connection from the pool. Caller manages the transaction.

    Use as a context manager: `with connect() as conn: ...` commits on
    success and rolls back on exception - identical behavior to the plain
    `psycopg.connect()` this replaced (see ConnectionPool.connection()'s
    docstring: "Apply the normal connection context behaviour"). On exit the
    connection is returned to the pool for reuse, not closed.
    """
    return _get_pool().connection()


def raw_connect() -> psycopg.Connection:
    """A single, non-pooled connection the caller fully owns - must call
    `.commit()`/`.close()` themselves. For one-off scripts that need manual
    control over the connection's lifecycle (e.g. db/embed_kb.py's long-lived
    connection with a commit after every batch, not one at exit) rather than
    the pool's checkout-and-auto-commit-on-exit contract. Everything on the
    request path should use `connect()` instead.
    """
    return psycopg.connect(dsn())
