-- Byte-identical content to db/init/12_character_claims.sql (that file
-- covers a FRESH volume; this one is applied by `python db/migrate.py` to an
-- already-running dev/VPS Postgres whose volume predates this file, so
-- db/init/*.sql never re-runs against it).

CREATE TABLE IF NOT EXISTS claimed_characters (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    player_guid TEXT NOT NULL REFERENCES players (guid),
    claimed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (player_guid)
);
CREATE INDEX IF NOT EXISTS claimed_characters_user_idx ON claimed_characters (user_id);

ALTER TABLE users ADD COLUMN IF NOT EXISTS active_claimed_character_id UUID
    REFERENCES claimed_characters (id) ON DELETE SET NULL;
