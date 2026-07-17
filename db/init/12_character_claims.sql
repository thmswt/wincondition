-- Character ownership claims (desktop-watcher-driven, docs/history TBD).
--
-- Replaces the old free-text `users.display_name`-as-character-name
-- heuristic (backend/app/comps.py: player_profile) with a real claim: the
-- desktop watcher tails the user's own live combat log and identifies their
-- character via the COMBATLOG_OBJECT_AFFILIATION_MINE unit-flag bit (0x1) -
-- deterministic, no free-text matching, supports alts (one row per claimed
-- character).
--
-- player_guid REFERENCES players(guid) - a user can claim a character before
-- ever uploading a match, so the claim-confirm handler must upsert a
-- `players` row itself first (same as load_arf.py already does per-match).
--
-- This file is also `db/migrations/0002_character_claims.sql`'s content,
-- byte-for-byte - see db/init/11_users.sql's comment for why (an
-- already-running dev/VPS Postgres never re-runs db/init/*.sql).

CREATE TABLE IF NOT EXISTS claimed_characters (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    player_guid TEXT NOT NULL REFERENCES players (guid),
    claimed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- One account per character - a claimed GUID can't be hijacked by a
    -- second user; name/class/realm are deliberately not duplicated here,
    -- read at query time via players/match_players (the same global
    -- identity tables every match already populates).
    UNIQUE (player_guid)
);
CREATE INDEX IF NOT EXISTS claimed_characters_user_idx ON claimed_characters (user_id);

-- Which claimed character is "active" for display purposes (Sidebar identity
-- card, Comps' class-specific tier list). ON DELETE SET NULL so unclaiming
-- the active character never leaves a dangling reference.
ALTER TABLE users ADD COLUMN IF NOT EXISTS active_claimed_character_id UUID
    REFERENCES claimed_characters (id) ON DELETE SET NULL;
