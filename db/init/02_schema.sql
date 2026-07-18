-- WinCondition Phase 2 schema.
--
-- This is the migration target for the ARF document (analyzer/arf.py, v1.x).
-- Each ARF section maps to the storage engine ARCHITECTURE.md prescribes:
--
--   ARF section                              -> engine        -> table(s)
--   metadata, statistics, players, matches   -> PostgreSQL    -> relational
--   stateSnapshots, arenaEvents, castTimeline-> TimescaleDB   -> hypertables
--   summaries / coaching reports / guides    -> pgvector      -> *_embedding
--
-- Nothing here re-derives combat facts; it only stores what the analyzer already
-- produced. The ARF JSON remains the contract — load_arf.py is the only writer.
--
-- TIME DIMENSION NOTE: Timescale hypertables partition on an integer or
-- timestamp column. ARF times are float seconds from gate-open (t=0), so each
-- time-series row carries both `t` (double, the ARF value) and `t_ms` (bigint
-- milliseconds, the hypertable partition key). Match-relative, not wall-clock:
-- t=0 is gate open, so the same range repeats per match — we always filter by
-- match_id alongside the time range.
--
-- EMBEDDING DIMENSION: vector(1024) targets Voyage (voyage-3, Anthropic's
-- recommended embedder). Change the two `vector(1024)` columns below if you use
-- a different model (e.g. 1536 for OpenAI text-embedding-3-*).

-- ===========================================================================
-- PostgreSQL — relational core
-- ===========================================================================

-- Global player identity, deduplicated across matches by GUID.
CREATE TABLE IF NOT EXISTS players (
    guid        TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    class       TEXT,
    first_seen  TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per analyzed match (the ARF `metadata` block, flattened + retained).
CREATE TABLE IF NOT EXISTS matches (
    id               TEXT PRIMARY KEY,           -- ARF file stem / match id
    arf_version      TEXT NOT NULL,
    map              TEXT,
    played_on        DATE,                        -- metadata.date
    played_at_time   TEXT,                        -- metadata.time (HH:MM, local)
    duration         DOUBLE PRECISION,            -- seconds
    bracket          TEXT,                        -- 2v2 / 3v3 ...
    friendly_comp    TEXT,
    enemy_comp       TEXT,
    winner           TEXT,                        -- Friendly / Enemy
    match_key        TEXT,                        -- metadata.matchKey (ARF >= 1.6); dedup identity
    match_type       TEXT,                        -- rated / skirmish / wargame (ARF >= 1.9 metadata.matchType, ArenaAnalytics-derived); null unless configured and this match correlates
    mmr              INTEGER,                     -- own team MMR (ARF >= 1.9 metadata.mmr, ArenaAnalytics-derived)
    enemy_mmr        INTEGER,                     -- enemy team MMR (ARF >= 1.9 metadata.enemyMmr)
    rating           INTEGER,                     -- personal ladder rating after this match (ARF >= 1.9 metadata.rating)
    rating_delta     INTEGER,                     -- rating change from this match (ARF >= 1.9 metadata.ratingDelta)
    metadata         JSONB NOT NULL,              -- full metadata block (fidelity)
    coaching_context JSONB,                       -- Stage-5 context (LLM input)
    prompt           TEXT,                        -- Stage-6 prompt, if written
    ingested_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- User annotations (not ARF-derived - the analyzer never sets these).
    -- load_arf.py preserves them across a re-ingest of the same match id.
    flagged          BOOLEAN NOT NULL DEFAULT FALSE, -- marked for later review
    notes            TEXT NOT NULL DEFAULT ''        -- free-text coaching notes
);

CREATE INDEX IF NOT EXISTS matches_comps_idx
    ON matches (friendly_comp, enemy_comp, bracket);
CREATE INDEX IF NOT EXISTS matches_played_on_idx ON matches (played_on DESC);
-- Plain UNIQUE allows multiple NULLs (pre-1.6 matches with no matchKey).
CREATE UNIQUE INDEX IF NOT EXISTS matches_match_key_idx ON matches (match_key);

-- Per-match participation (ARF metadata.players[]). team/diedAt are match-local.
CREATE TABLE IF NOT EXISTS match_players (
    match_id     TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    player_guid  TEXT NOT NULL REFERENCES players (guid),
    name         TEXT NOT NULL,
    class        TEXT,
    team         TEXT NOT NULL,                   -- friendly / enemy
    died_at      DOUBLE PRECISION,                -- seconds, NULL if survived
    left_at      DOUBLE PRECISION,                -- seconds, voluntary departure (ARF >= 1.5 player.leftAt)
    server       TEXT,                            -- realm (ARF >= 1.7 player.server); null pre-1.7 / same-realm logs
    spec         TEXT,                            -- spec id, e.g. "restoration" (ARF >= 1.8 player.spec); null if no signal fired
    faction      TEXT,                            -- Alliance/Horde (ARF >= 1.9 player.faction, from the optional ArenaAnalytics addon source - not derivable from the combat log itself); null unless configured and this match correlates
    race         TEXT,                            -- e.g. "Night Elf" (ARF >= 1.9 player.race, same ArenaAnalytics source as faction)
    PRIMARY KEY (match_id, player_guid)
);

-- Flattened per-actor tallies (ARF statistics.*). "Actor" not "player" because
-- pets get their own rows (e.g. "Bravo (pet)"); is_pet flags them.
CREATE TABLE IF NOT EXISTS match_actor_stats (
    match_id          TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    actor             TEXT NOT NULL,
    is_pet            BOOLEAN NOT NULL DEFAULT FALSE,
    -- NULL means the actor was absent from that stat's dict in the ARF (vs. a
    -- genuine 0, which only effectiveHealing can produce). The reconstructed ARF
    -- includes an actor in a stat dict iff its column here is non-NULL.
    damage_done       BIGINT,
    effective_healing BIGINT,
    cc_applied        INTEGER,
    interrupts        INTEGER,
    dispels           INTEGER,
    PRIMARY KEY (match_id, actor)
);

-- The nested, non-scalar statistics that don't flatten to columns, kept as JSONB
-- (one row per match): cooldownUsage, cooldownsByCategory, buff/debuff uptime.
CREATE TABLE IF NOT EXISTS match_statistics (
    match_id             TEXT PRIMARY KEY REFERENCES matches (id) ON DELETE CASCADE,
    cooldown_usage       JSONB,
    cooldowns_by_category JSONB,
    buff_uptime          JSONB,
    debuff_uptime        JSONB
);

-- Detected mistakes (ARF mistakes[]). Few per match -> relational, not a
-- hypertable. Evidence (timestamps + what happened) kept verbatim as JSONB.
CREATE TABLE IF NOT EXISTS match_mistakes (
    match_id    TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    idx         INTEGER NOT NULL,                 -- order within the match
    category    TEXT,
    title       TEXT,
    t           DOUBLE PRECISION,
    clock       TEXT,
    severity    TEXT,
    confidence  DOUBLE PRECISION,
    player      TEXT,
    reason      TEXT,
    evidence    JSONB,
    PRIMARY KEY (match_id, idx)
);

-- ===========================================================================
-- TimescaleDB — replay time-series (hypertables)
-- ===========================================================================

-- 1s arena state snapshots (ARF stateSnapshots[], one row per player per second).
CREATE TABLE IF NOT EXISTS state_snapshots (
    match_id    TEXT NOT NULL,
    t_ms        BIGINT NOT NULL,                  -- hypertable partition key
    t           DOUBLE PRECISION NOT NULL,        -- ARF seconds
    player      TEXT NOT NULL,
    hp          INTEGER,
    alive       BOOLEAN,
    drinking    BOOLEAN,                          -- present in ARF only when true
    mana_pct    INTEGER,
    power_type  TEXT,
    pos_x       DOUBLE PRECISION,                 -- ARF rounds to 1 decimal
    pos_y       DOUBLE PRECISION,
    buffs       TEXT[],
    debuffs     TEXT[],
    cc          TEXT[],
    stacks      JSONB,                             -- {aura: count}, only auras > 1 stack
    PRIMARY KEY (match_id, player, t_ms)
);
SELECT create_hypertable('state_snapshots', 't_ms',
    chunk_time_interval => 600000,               -- 10 min (600 000 ms) chunks
    if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS state_snapshots_match_t_idx
    ON state_snapshots (match_id, t_ms DESC);

-- Stage-3 arena events (ARF arenaEvents[]): CC chains, cooldowns, deaths, kill
-- windows, dispels, interrupts... Heterogeneous payloads -> common columns plus
-- the full event object as JSONB for fields specific to each type.
CREATE TABLE IF NOT EXISTS arena_events (
    match_id    TEXT NOT NULL,
    ord         INTEGER NOT NULL,                 -- original index in arenaEvents[]
    t_ms        BIGINT NOT NULL,
    t           DOUBLE PRECISION NOT NULL,
    type        TEXT NOT NULL,                    -- COOLDOWN_USED, CC_CHAIN, ...
    player      TEXT,
    team        TEXT,
    spell       TEXT,
    spell_id    INTEGER,
    category    TEXT,                             -- offensive/defensive/utility/cc
    clock       TEXT,
    data        JSONB NOT NULL                    -- full event (fidelity)
);
SELECT create_hypertable('arena_events', 't_ms',
    chunk_time_interval => 600000, if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS arena_events_match_t_idx ON arena_events (match_id, t_ms);
CREATE INDEX IF NOT EXISTS arena_events_type_idx ON arena_events (match_id, type);
-- Soft reference only (no FK): spell_id is the real Blizzard/Wowhead spell id
-- and can be joined against spells.wowhead_id, but a match must still ingest
-- cleanly even if the spell isn't curated yet (see spells.py's "unknown
-- spells fall through as untyped" principle) - indexed for that join, not
-- constrained by it.
CREATE INDEX IF NOT EXISTS arena_events_spell_id_idx ON arena_events (spell_id);

-- Per-player ability casts (ARF castTimeline[]) — the Replay matrix lanes.
CREATE TABLE IF NOT EXISTS cast_timeline (
    match_id    TEXT NOT NULL,
    ord         INTEGER NOT NULL,                 -- original index in castTimeline[]
    t_ms        BIGINT NOT NULL,
    t           DOUBLE PRECISION NOT NULL,
    player      TEXT,
    team        TEXT,
    spell       TEXT,
    spell_id    INTEGER,
    clock       TEXT,
    target      TEXT                              -- cast target's short name, when resolvable
);
SELECT create_hypertable('cast_timeline', 't_ms',
    chunk_time_interval => 600000, if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS cast_timeline_match_t_idx ON cast_timeline (match_id, t_ms);
-- Soft reference only (no FK) - same rationale as arena_events_spell_id_idx.
CREATE INDEX IF NOT EXISTS cast_timeline_spell_id_idx ON cast_timeline (spell_id);

-- ===========================================================================
-- pgvector — RAG knowledge base + retrievable match artifacts
-- ===========================================================================

-- Curated knowledge (IMPLEMENTATION.md › RAG Knowledge Base): matchup guides,
-- arena principles, CC/DR rules, cooldown-trade rules, gladiator notes. Retrieved
-- by bracket/comp/map/mistakes to fill coachingContext.matchupKnowledge.
-- This knowledge is NEVER embedded in a replay; it lives only here.
CREATE TABLE IF NOT EXISTS kb_documents (
    id            BIGSERIAL PRIMARY KEY,
    doc_type      TEXT NOT NULL,                  -- matchup_guide / principle / cc_rule / ...
    title         TEXT,
    content       TEXT NOT NULL,
    bracket       TEXT,
    friendly_comp TEXT,
    enemy_comp    TEXT,
    map           TEXT,
    metadata      JSONB,
    embedding     vector(1024),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS kb_documents_embedding_idx
    ON kb_documents USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS kb_documents_filter_idx
    ON kb_documents (doc_type, bracket, friendly_comp, enemy_comp);

-- Generated, retrievable per-match text: the match summary and the LLM coaching
-- report. Stored with embeddings so past reports become retrievable context for
-- future similar matchups (ARCHITECTURE.md › Caching).
CREATE TABLE IF NOT EXISTS match_summaries (
    id          BIGSERIAL PRIMARY KEY,
    match_id    TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,                    -- summary / coaching_report
    content     TEXT NOT NULL,
    embedding   vector(1024),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (match_id, kind)
);
CREATE INDEX IF NOT EXISTS match_summaries_embedding_idx
    ON match_summaries USING hnsw (embedding vector_cosine_ops);

-- Coach Chat history (Phase 2). Plain relational, no embedding column -
-- individual chat turns aren't semantically searched; retrieval for a chat
-- reply comes from kb_documents via backend/app/rag.py, keyed off the
-- user's message text, not from past chat messages. `sources` records which
-- kb_documents rows (if any) were retrieved for an assistant reply, so the
-- UI can show citations without a second query.
CREATE TABLE IF NOT EXISTS match_chat_messages (
    id          BIGSERIAL PRIMARY KEY,
    match_id    TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    role        TEXT NOT NULL,                    -- 'user' | 'assistant'
    content     TEXT NOT NULL,
    sources     JSONB,                             -- rag.search() results used (assistant only)
    at_seconds  DOUBLE PRECISION,                  -- Replay timestamp this question was asked from (user only); null for a whole-match question
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS match_chat_messages_match_idx
    ON match_chat_messages (match_id, created_at);
