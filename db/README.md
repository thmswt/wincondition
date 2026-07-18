# WinCondition storage (Phase 2)

PostgreSQL + **TimescaleDB** + **pgvector**, one instance, run via Docker. This
implements `IMPLEMENTATION.md` › Storage Architecture and is the Phase 2 target
in `ARCHITECTURE.md`. The **ARF document stays the contract** — the database is a
migration target populated from `out/<id>.arf.json`, never a place where combat
facts get re-derived.

## Why one container

`timescale/timescaledb-ha:pg17` bundles all three engines, so it's a single
Postgres with two extensions — one connection, one transaction boundary:

| ARF section | Engine | Tables |
|---|---|---|
| `metadata`, `statistics`, players | PostgreSQL (relational) | `matches`, `players`, `match_players`, `match_actor_stats`, `match_statistics`, `match_mistakes` |
| `stateSnapshots`, `arenaEvents`, `castTimeline` | TimescaleDB (hypertables) | `state_snapshots`, `arena_events`, `cast_timeline` |
| summaries, coaching reports, matchup/class guides, principles | pgvector | `kb_documents`, `match_summaries` |
| spell/class/spec reference data | PostgreSQL (relational) | `spells`, `classes`, `specs` |

## Bring it up

```bash
cp .env.example .env            # from repo root; edit credentials if you like
docker compose up -d            # starts the db, runs db/init/*.sql once
docker compose ps               # wait for "healthy"
python db/migrate.py            # apply any schema changes db/init/*.sql missed
```

The `db/init/*.sql` scripts (extensions, then schema) run **only on first
volume creation**. To re-apply them from scratch:

```bash
docker compose down -v && docker compose up -d   # drops the data volume
```

**Most local dev environments already have a populated volume**, so a schema
change added after your volume was created (e.g. `db/init/11_users.sql`'s
`users`/`api_keys` tables) never runs against it automatically —
`python db/migrate.py` is the path for those: it applies any
`db/migrations/NNNN_*.sql` not yet recorded (via a `schema_migrations`
bookkeeping table), idempotent and safe to run after every pull even with
nothing pending. A genuinely fresh volume gets the same schema from
`db/init/*.sql` already; running the migrator on top is harmless.

## Load a match

`analyze.py` writes the ARF; the loader copies it into the DB (idempotent — a
re-load replaces the match):

```bash
python analyze.py logs/WoWCombatLog.txt          # -> out/replay.arf.json
pip install -r backend/requirements.txt          # psycopg
python -m backend.app.db.load_arf out/replay.arf.json
```

## Inspect

```bash
docker compose exec db psql -U wincondition -d wincondition

\dx                                  -- extensions: timescaledb, vector
\dt                                  -- tables
SELECT id, map, friendly_comp, enemy_comp, winner, duration FROM matches;
SELECT count(*) FROM state_snapshots;
SELECT type, count(*) FROM arena_events GROUP BY type ORDER BY 2 DESC;
SELECT * FROM timescaledb_information.hypertables;

-- join a hypertable out to spell metadata for replay/scrubbing (soft
-- reference - spell_id has no FK, so this is always a LEFT JOIN)
SELECT ae.t, ae.type, ae.spell, s.school, s.cc_kind, s.icon
FROM arena_events ae
LEFT JOIN spells s ON s.wowhead_id = ae.spell_id
WHERE ae.match_id = 'replay' ORDER BY ae.t LIMIT 20;
```

## Regenerating the seed scripts

`db/init/03_comps.sql` through `10_mistakes.sql` are all generated - never
hand-edit them. After changing the hand-curated source, re-run the matching
generator so a fresh volume stays in sync:

```bash
python db/generate_comp_tiers_sql.py      # db/files/tier_lists (*.md + comp_meta.json) -> 03_comps.sql
python db/generate_matchup_markdown.py    # addon Lua -> db/files/matchups
python db/generate_matchups_sql.py        # db/files/matchups -> 04_matchups.sql
python db/generate_principles_sql.py      # db/files/principles -> 06_principles.sql
python db/generate_classguides_sql.py     # db/files/guides -> 07_classguides.sql
python db/generate_wow_classes_sql.py     # reference/classes.json -> 08_wow_classes.sql
python db/generate_spells_sql.py          # reference/spells.json -> 09_spells.sql
python db/generate_mistakes_sql.py        # db/files/mistakes -> 10_mistakes.sql
python db/embed_kb.py                     # kb_documents -> Voyage embeddings (needs VOYAGE_API_KEY)
```

`db/generate_matches_sql.py` (regenerates `05_matches.sql`) has one extra
precondition since Phase A's `matches.user_id` column landed: run it only
against a DB that has **not yet** had `db/migrations/0001_users_and_api_keys.sql`
applied (i.e. freshly bootstrapped from `db/init/*.sql` alone, before running
`db/migrate.py`). It works via `pg_dump`, which dumps whatever columns
physically exist on `matches` at the time — running it against an
already-migrated dev DB would bake a `user_id` column into `05_matches.sql`'s
INSERT statements, which don't exist yet on a fresh volume at that init
file's position (`05` runs before `11_users.sql`/the migration adds the
column), breaking a from-scratch bootstrap.

`db/embed_kb.py` is different from the others: it runs live against the DB
(embeddings come from an API call, not a local file), so it isn't a seed
script and doesn't need `db/init/*.sql` regeneration first — but it does need
to run **after** any of the generators above that changed `content`, or the
embedding goes stale relative to the text it's supposed to represent. Default
mode only embeds rows with `embedding IS NULL`; pass `--all` to force a full
re-embed after a content change. See `backend/app/embeddings.py` for the
provider/cost rationale (Voyage AI voyage-4, effectively free at this
corpus's size).

`db/files/tier_lists/TBC_PvP_{Class}_{Spec}_Tier_List.md` (the per-guide comp
tier lists linked from a class guide's "Best Arena Compositions" section)
aren't seeded as their own rows - they're captured inside the linked guide's
`kb_documents.metadata.tierList`, since `backend/app/classguides.py` reads
them together as one unit.

`reference/classes.json` also regenerates
`frontend/src/lib/wow_data.generated.ts` via `python tools/build_wow_data_ts.py`
- the frontend's class/spec presentation constants, so there's no third copy
to keep in sync by hand.

Since `db/init/*.sql` only runs on first volume creation (see below), adding
a new generated init file needs the same `docker compose down -v && up -d`
reset as any other schema change here.

## Notes

- **Time dimension.** Timescale partitions on integers, but ARF times are float
  seconds from gate-open. Each time-series row stores both `t` (the ARF double)
  and `t_ms` (bigint ms, the partition key). Times are match-relative (t=0 = gate
  open), so always filter by `match_id` alongside any time range.
- **Embedding dimension** is `vector(1024)` (Voyage `voyage-3`). Change the two
  `vector(1024)` columns in `02_schema.sql` for a different embedder.
- **The `embedding` column ships empty.** `matchupKnowledge` is already wired via
  an exact-match `kb_documents` lookup by (bracket, comp, comp) — see
  `backend/app/brain.py: matchup_knowledge_for()`. Embedding curated guides and
  generated coaching reports for semantic (fuzzy/nearby-comp) retrieval is the
  next Phase 2 step; the schema and indexes are ready for it.
- The API can read from this DB: set `WINCONDITION_STORAGE=postgres` and the
  repository dispatcher (`backend/app/store.py`) serves from Postgres via
  `store_pg.py` instead of files — same endpoints, same ARF payload.
