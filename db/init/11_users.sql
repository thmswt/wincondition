-- Web login + API-key auth (Phase A: docs/remote_client_architecture.md §2).
--
-- `users`/`api_keys` are new; `matches` gets a nullable `user_id` FK so
-- ownership is scoped only at the match level - every child table
-- (match_players, match_actor_stats, state_snapshots, ...) already joins
-- through match_id, so ownership checks become a JOIN + WHERE, not a column
-- on every table.
--
-- match_key dedup was a GLOBAL unique index (matches_match_key_idx); it must
-- become per-user now that two different users' matches can share the same
-- gate-open/roster-derived key in theory. NULLs never collide with each
-- other in a Postgres unique index, so pre-existing seed rows (user_id NULL)
-- and pre-ARF-1.6 matches (match_key NULL) never spuriously conflict.
--
-- No new extension needed - gen_random_uuid() has been built into core
-- Postgres since v13 (this stack runs pg17).
--
-- This file is also `db/migrations/0001_users_and_api_keys.sql`'s content,
-- byte-for-byte, so an already-running dev/VPS Postgres (whose volume
-- predates this file, so db/init/*.sql never re-runs against it) picks up
-- the same schema via `python db/migrate.py` instead.

CREATE TABLE IF NOT EXISTS users (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    display_name  TEXT
);

CREATE TABLE IF NOT EXISTS api_keys (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    key_prefix   TEXT NOT NULL,
    key_hash     TEXT NOT NULL,
    label        TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_used_at TIMESTAMPTZ,
    revoked_at   TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS api_keys_prefix_idx ON api_keys (key_prefix);
CREATE UNIQUE INDEX IF NOT EXISTS api_keys_hash_idx ON api_keys (key_hash);

ALTER TABLE matches ADD COLUMN IF NOT EXISTS user_id UUID REFERENCES users (id);
CREATE INDEX IF NOT EXISTS matches_user_idx ON matches (user_id, ingested_at DESC);

-- match_key dedup must be scoped per user now (was a global unique index).
DROP INDEX IF EXISTS matches_match_key_idx;
CREATE UNIQUE INDEX IF NOT EXISTS matches_user_match_key_idx ON matches (user_id, match_key);
