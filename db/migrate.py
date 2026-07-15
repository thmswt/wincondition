"""Apply pending `db/migrations/NNNN_*.sql` files to an already-running Postgres.

`db/init/*.sql` only runs on first volume creation (see db/README.md), so a
schema change needs a real migration path for every dev/VPS Postgres that's
already up and has data in it. This is that path: a `schema_migrations`
bookkeeping table records which migration files have already been applied (by
filename stem), and this script applies whatever's new, each in its own
transaction, in filename order.

Idempotent - safe to run after every pull, even with nothing pending.

Run from the repo root:  python db/migrate.py
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.app.db import connection  # noqa: E402

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def ensure_bookkeeping_table(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version    TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
    conn.commit()


def applied_versions(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT version FROM schema_migrations")
        return {row[0] for row in cur.fetchall()}


def pending_migrations(conn) -> list[Path]:
    done = applied_versions(conn)
    return [
        path for path in sorted(MIGRATIONS_DIR.glob("*.sql"))
        if path.stem not in done
    ]


def apply_one(conn, path: Path) -> None:
    sql_text = path.read_text(encoding="utf-8")
    try:
        with conn.cursor() as cur:
            cur.execute(sql_text)
            cur.execute(
                "INSERT INTO schema_migrations (version) VALUES (%s)", (path.stem,)
            )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        print(f"migration '{path.name}' failed: {exc}\n"
              f"Fix the issue and re-run db/migrate.py - earlier migrations "
              f"already committed are unaffected.", file=sys.stderr)
        raise


def main() -> int:
    conn = connection.raw_connect()
    try:
        ensure_bookkeeping_table(conn)
        pending = pending_migrations(conn)
        if not pending:
            print("no pending migrations")
            return 0
        for path in pending:
            apply_one(conn, path)
            print(f"applied {path.name}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
