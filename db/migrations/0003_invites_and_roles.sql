-- Invite-only signup + basic RBAC groundwork (admin area, Phase A follow-up).
--
-- invites mirrors api_keys' shape exactly: hash + short prefix stored, raw
-- token shown once at creation, soft-revoke via revoked_at. users.role/
-- is_active lay groundwork for a future "certain roles can create guides"
-- permission system - only role='admin'|'member' exists today, no
-- permission checks are wired to it yet beyond the admin area itself.
--
-- This file is also db/migrations/0003_invites_and_roles.sql's content,
-- byte-for-byte - see db/init/11_users.sql's comment for why (an
-- already-running dev/VPS Postgres never re-runs db/init/*.sql).

CREATE TABLE IF NOT EXISTS invites (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email                TEXT NOT NULL,
    role                 TEXT NOT NULL DEFAULT 'member',
    token_prefix         TEXT NOT NULL,
    token_hash           TEXT NOT NULL,
    created_by           UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at           TIMESTAMPTZ NOT NULL,
    redeemed_at          TIMESTAMPTZ,
    redeemed_by_user_id  UUID REFERENCES users (id) ON DELETE SET NULL,
    revoked_at           TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS invites_token_prefix_idx ON invites (token_prefix);
CREATE UNIQUE INDEX IF NOT EXISTS invites_token_hash_idx ON invites (token_hash);
CREATE INDEX IF NOT EXISTS invites_email_idx ON invites (lower(email));

ALTER TABLE users ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'member';
ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT true;
