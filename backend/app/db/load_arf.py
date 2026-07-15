"""Load an ARF document into Postgres + TimescaleDB + pgvector (Phase 2 ingest).

This is the migration path ARCHITECTURE.md describes: the ARF JSON the analyzer
writes to `out/<id>.arf.json` is the source, and this maps each section onto the
storage engine for it. It is the ONLY writer of replay data — it copies what the
analyzer produced and derives nothing new.

Idempotent: re-loading a match deletes its existing rows first (inside one
transaction), so re-running after a re-analyze cleanly replaces the data.

    python -m backend.app.db.load_arf out/replay.arf.json
    python -m backend.app.db.load_arf out/replay.arf.json --id ladder-2026-06-23
    python -m backend.app.db.load_arf out/replay.arf.json --user-id <uuid>

The match id defaults to the ARF filename stem (`replay.arf.json` -> `replay`),
matching the file-backed store's id convention so both phases agree.

Omitting `--user-id` loads an **unowned** match (`matches.user_id IS NULL`) —
a deliberate dev-only convention (Phase A, remote_client_architecture.md §2):
inspectable via `psql` but invisible through every real signed-up user's
scoped API queries (`WHERE user_id = %s` never matches NULL). Pass
`--user-id` to attribute the match to a real account instead.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from .connection import connect

_ARF_SUFFIX = ".arf.json"


def _t_ms(t: float) -> int:
    return int(round(float(t) * 1000))


def _is_pet(actor: str) -> bool:
    return actor.endswith("(pet)")


def _match_id_from_path(path: Path) -> str:
    name = path.name
    return name[: -len(_ARF_SUFFIX)] if name.endswith(_ARF_SUFFIX) else path.stem


# The three hypertables' row shapes, factored out so `load()` and
# `db/generate_matches_sql.py` (which renders these as literal SQL for
# db/init/*.sql, since a plain `pg_dump` of a hypertable only dumps its own
# empty parent storage - the rows live in per-chunk tables it won't discover
# through a name filter) share one derivation instead of two.
SNAPSHOTS_SQL = """
    INSERT INTO state_snapshots (match_id, t_ms, t, player, hp, alive,
        drinking, mana_pct, power_type, pos_x, pos_y, buffs, debuffs, cc, stacks)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
EVENTS_SQL = """
    INSERT INTO arena_events (match_id, ord, t_ms, t, type, player, team,
        spell, spell_id, category, clock, data)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
CASTS_SQL = """
    INSERT INTO cast_timeline (match_id, ord, t_ms, t, player, team,
        spell, spell_id, clock, target)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


def snapshot_rows(match_id: str, doc: dict) -> list[tuple]:
    rows = []
    for snap in doc.get("stateSnapshots", []):
        t = snap.get("t")
        for player, st in snap.get("players", {}).items():
            pos = st.get("pos") or [None, None]
            rows.append((
                match_id, _t_ms(t), t, player, st.get("hp"), st.get("alive"),
                st.get("drinking"), st.get("manaPct"), st.get("powerType"),
                pos[0], pos[1],
                st.get("buffs", []), st.get("debuffs", []), st.get("cc", []),
                Jsonb(st.get("stacks")) if st.get("stacks") else None,
            ))
    return rows


def event_rows(match_id: str, doc: dict) -> list[tuple]:
    return [
        (match_id, i, _t_ms(e.get("t", 0)), e.get("t"), e.get("type"),
         e.get("player"), e.get("team"), e.get("spell"), e.get("spellId"),
         e.get("category"), e.get("clock"), Jsonb(e))
        for i, e in enumerate(doc.get("arenaEvents", []))
    ]


def cast_rows(match_id: str, doc: dict) -> list[tuple]:
    return [
        (match_id, i, _t_ms(c.get("t", 0)), c.get("t"), c.get("player"),
         c.get("team"), c.get("spell"), c.get("spellId"), c.get("clock"),
         c.get("target"))
        for i, c in enumerate(doc.get("castTimeline", []))
    ]


def load(conn: psycopg.Connection, match_id: str, doc: dict,
         prompt: str | None = None, user_id: str | None = None) -> dict:
    """Upsert one ARF document. Returns a row-count summary. Caller commits.

    `user_id` is appended last (not inserted earlier) so existing 4-positional-
    arg callers (db/generate_matches_sql.py) keep working unchanged. None
    loads an unowned dev-only match - see this module's docstring.
    """
    meta = doc.get("metadata", {})
    stats = doc.get("statistics", {})
    counts: dict[str, int] = {}

    with conn.cursor() as cur:
        # A re-ingest (re-upload of the same log) must not wipe the user's
        # review flag/notes - they aren't ARF-derived, so carry them over.
        cur.execute("SELECT flagged, notes FROM matches WHERE id = %s", (match_id,))
        existing = cur.fetchone()
        flagged, notes = existing if existing else (False, "")

        # Replace any prior load of this match. Relational children cascade via
        # FK on the matches delete; the hypertables carry match_id as a plain
        # column (no FK), so clear those explicitly first.
        for table in ("state_snapshots", "arena_events", "cast_timeline"):
            cur.execute(f"DELETE FROM {table} WHERE match_id = %s", (match_id,))
        cur.execute("DELETE FROM matches WHERE id = %s", (match_id,))

        # --- relational: matches ----------------------------------------
        cur.execute(
            """
            INSERT INTO matches (id, arf_version, map, played_on, played_at_time,
                duration, bracket, friendly_comp, enemy_comp, winner, match_key,
                match_type, mmr, enemy_mmr, rating, rating_delta,
                metadata, coaching_context, prompt, flagged, notes, user_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                match_id, doc.get("version"), meta.get("map"), meta.get("date"),
                meta.get("time"), meta.get("duration"), meta.get("bracket"),
                meta.get("friendlyComp"), meta.get("enemyComp"), meta.get("winner"),
                meta.get("matchKey"),
                meta.get("matchType"), meta.get("mmr"), meta.get("enemyMmr"),
                meta.get("rating"), meta.get("ratingDelta"),
                Jsonb(meta), Jsonb(doc.get("coachingContext")), prompt,
                flagged, notes, user_id,
            ),
        )

        # --- relational: players + match_players ------------------------
        players = meta.get("players", [])
        for p in players:
            guid = p.get("guid")
            if not guid:
                continue
            cur.execute(
                """
                INSERT INTO players (guid, name, class) VALUES (%s, %s, %s)
                ON CONFLICT (guid) DO UPDATE
                  SET name = EXCLUDED.name,
                      class = COALESCE(EXCLUDED.class, players.class),
                      last_seen = now()
                """,
                (guid, p.get("name"), p.get("class")),
            )
            cur.execute(
                """
                INSERT INTO match_players
                    (match_id, player_guid, name, class, team, died_at, left_at,
                     server, spec, faction, race)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (match_id, guid, p.get("name"), p.get("class"),
                 p.get("team"), p.get("diedAt"), p.get("leftAt"),
                 p.get("server"), p.get("spec"),
                 p.get("faction"), p.get("race")),
            )
        counts["match_players"] = len(players)

        # --- relational: per-actor stats --------------------------------
        actors = set()
        for key in ("damageDone", "effectiveHealing", "ccApplied",
                    "interrupts", "dispels"):
            actors.update(stats.get(key, {}).keys())
        for actor in sorted(actors):
            cur.execute(
                """
                INSERT INTO match_actor_stats (match_id, actor, is_pet,
                    damage_done, effective_healing, cc_applied, interrupts, dispels)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    match_id, actor, _is_pet(actor),
                    # .get() -> None for actors absent from a given dict, so the
                    # reconstructed ARF omits them (NULL != a genuine 0).
                    stats.get("damageDone", {}).get(actor),
                    stats.get("effectiveHealing", {}).get(actor),
                    stats.get("ccApplied", {}).get(actor),
                    stats.get("interrupts", {}).get(actor),
                    stats.get("dispels", {}).get(actor),
                ),
            )
        counts["match_actor_stats"] = len(actors)

        # nested statistics that don't flatten -> one JSONB row
        cur.execute(
            """
            INSERT INTO match_statistics (match_id, cooldown_usage,
                cooldowns_by_category, buff_uptime, debuff_uptime)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                match_id,
                Jsonb(stats.get("cooldownUsage")),
                Jsonb(stats.get("cooldownsByCategory")),
                Jsonb(stats.get("buffUptime")),
                Jsonb(stats.get("debuffUptime")),
            ),
        )

        # --- relational: mistakes ---------------------------------------
        mistakes = doc.get("mistakes", [])
        cur.executemany(
            """
            INSERT INTO match_mistakes (match_id, idx, category, title, t, clock,
                severity, confidence, player, reason, evidence)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            [
                (match_id, i, m.get("category"), m.get("title"), m.get("t"),
                 m.get("clock"), m.get("severity"), m.get("confidence"),
                 m.get("player"), m.get("reason"), Jsonb(m.get("evidence")))
                for i, m in enumerate(mistakes)
            ],
        )
        counts["match_mistakes"] = len(mistakes)

        # --- timescale: state snapshots ---------------------------------
        snap_rows = snapshot_rows(match_id, doc)
        cur.executemany(SNAPSHOTS_SQL, snap_rows)
        counts["state_snapshots"] = len(snap_rows)

        # --- timescale: arena events ------------------------------------
        ev_rows = event_rows(match_id, doc)
        cur.executemany(EVENTS_SQL, ev_rows)
        counts["arena_events"] = len(ev_rows)

        # --- timescale: cast timeline -----------------------------------
        ct_rows = cast_rows(match_id, doc)
        cur.executemany(CASTS_SQL, ct_rows)
        counts["cast_timeline"] = len(ct_rows)

    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Load an ARF document into Postgres.")
    ap.add_argument("arf", type=Path, help="path to <match>.arf.json")
    ap.add_argument("--id", dest="match_id", default=None,
                    help="match id (default: ARF filename stem)")
    ap.add_argument("--user-id", dest="user_id", default=None,
                    help="owning user's UUID (omit for a dev-only unowned "
                         "match, invisible via the multi-tenant API)")
    args = ap.parse_args(argv)

    if not args.arf.is_file():
        print(f"error: no such file: {args.arf}", file=sys.stderr)
        return 2

    with open(args.arf, encoding="utf-8") as fh:
        doc = json.load(fh)
    match_id = args.match_id or _match_id_from_path(args.arf)

    prompt_path = args.arf.with_name(match_id + ".prompt.txt")
    prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else None

    with connect() as conn:
        counts = load(conn, match_id, doc, prompt, user_id=args.user_id)
        # `with connect()` commits on clean exit.

    rows = ", ".join(f"{k}={v}" for k, v in counts.items())
    print(f"loaded match '{match_id}' ({doc.get('version')}): {rows}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
