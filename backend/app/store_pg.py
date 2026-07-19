"""Postgres-backed match repository (Phase 2).

Implements the exact same surface as `store_file.py` (valid_id / list_ids /
load_arf / load_prompt / save / summary + MatchNotFound), but reads from the
Postgres + TimescaleDB instance instead of `out/*.arf.json`. `store.py` selects
between the two backends, so nothing above it (routers, jobs) changes.

`load_arf` reconstructs the ARF document from the normalized tables. The goal is
that it equals the file-backed ARF (Python deep-equality): same sections, same
values, same list ordering — so both phases serve the same payload to the
frontend. Writes go through the shared `db/load_arf.py` ingest.
"""

from __future__ import annotations

import json
import re

from psycopg.rows import dict_row

from .db import connection
from .db import load_arf as _ingest

_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class MatchNotFound(Exception):
    """Raised when no match row exists for the requested id."""


def valid_id(match_id: str) -> bool:
    """Same id guard as the file backend (ids are simple stems)."""
    return bool(_ID_RE.match(match_id)) and ".." not in match_id


def list_ids(user_id: str) -> list[str]:
    """All of this user's known match ids, newest first by ingest time."""
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM matches WHERE user_id = %s ORDER BY ingested_at DESC, id",
            (user_id,),
        )
        return [row[0] for row in cur.fetchall()]


def list_unenriched_ids(user_id: str, limit: int) -> list[str]:
    """Newest `limit` match ids still missing ArenaAnalytics enrichment
    (match_type IS NULL) — used by ingest.py's backfill pass."""
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM matches WHERE user_id = %s AND match_type IS NULL "
            "ORDER BY ingested_at DESC LIMIT %s",
            (user_id, limit),
        )
        return [row[0] for row in cur.fetchall()]


def find_by_key(key: str, user_id: str) -> str | None:
    """This user's match id already stored under this matchKey (ARF >= 1.6),
    or None. Dedup is scoped per-user (matches_user_match_key_idx)."""
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM matches WHERE match_key = %s AND user_id = %s",
            (key, user_id),
        )
        row = cur.fetchone()
        return row[0] if row else None


def _snapshot_player(row: dict) -> dict:
    """Rebuild one player's snapshot object with the ARF key-presence rules."""
    snap: dict = {
        "hp": row["hp"],
        "alive": row["alive"],
        "buffs": row["buffs"] or [],
        "debuffs": row["debuffs"] or [],
    }
    if row["cc"]:                       # omitted in the ARF when no CC is active
        snap["cc"] = row["cc"]
    if row["drinking"]:                 # only present when true
        snap["drinking"] = True
    if row["mana_pct"] is not None:     # manaPct + powerType travel together
        snap["manaPct"] = row["mana_pct"]
        snap["powerType"] = row["power_type"]
    if row["pos_x"] is not None:
        snap["pos"] = [round(row["pos_x"], 1), round(row["pos_y"], 1)]
    if row["stacks"]:                   # omitted in the ARF when no aura is stacked
        snap["stacks"] = row["stacks"]
    return snap


def _ms(t: float) -> int:
    return int(round(t * 1000))


def _range_clause(params: list, t_from_ms: int | None, t_to_ms: int | None) -> str:
    """`AND t_ms >= /<= ...` fragments for whichever bounds are set, appending
    their values to `params` in place. Empty string (no-op) when both are
    None, so callers get the exact same query as before this feature existed."""
    clause = ""
    if t_from_ms is not None:
        clause += " AND t_ms >= %s"
        params.append(t_from_ms)
    if t_to_ms is not None:
        clause += " AND t_ms <= %s"
        params.append(t_to_ms)
    return clause


def _state_snapshots(
    cur, match_id: str, t_from_ms: int | None = None, t_to_ms: int | None = None
) -> list[dict]:
    params: list = [match_id]
    clause = _range_clause(params, t_from_ms, t_to_ms)
    cur.execute(
        f"""
        SELECT t_ms, t, player, hp, alive, drinking, mana_pct, power_type,
               pos_x, pos_y, buffs, debuffs, cc, stacks
        FROM state_snapshots WHERE match_id = %s{clause}
        ORDER BY t_ms, player
        """,
        params,
    )
    snapshots: list[dict] = []
    cur_t_ms: int | None = None
    current: dict | None = None
    for row in cur.fetchall():
        if row["t_ms"] != cur_t_ms:
            cur_t_ms = row["t_ms"]
            current = {"t": row["t"], "players": {}}
            snapshots.append(current)
        current["players"][row["player"]] = _snapshot_player(row)
    return snapshots


def _arena_events(
    cur, match_id: str, t_from_ms: int | None = None, t_to_ms: int | None = None
) -> list[dict]:
    params: list = [match_id]
    clause = _range_clause(params, t_from_ms, t_to_ms)
    cur.execute(
        f"SELECT data FROM arena_events WHERE match_id = %s{clause} ORDER BY ord",
        params,
    )
    return [r["data"] for r in cur.fetchall()]


def _cast_timeline(
    cur, match_id: str, t_from_ms: int | None = None, t_to_ms: int | None = None
) -> list[dict]:
    params: list = [match_id]
    clause = _range_clause(params, t_from_ms, t_to_ms)
    cur.execute(
        f"""
        SELECT t, clock, player, team, spell, spell_id, target
        FROM cast_timeline WHERE match_id = %s{clause} ORDER BY ord
        """,
        params,
    )
    out = []
    for r in cur.fetchall():
        c = {"t": r["t"], "clock": r["clock"], "player": r["player"],
             "team": r["team"], "spell": r["spell"], "spellId": r["spell_id"]}
        if r["target"]:                 # omitted in the ARF when unresolved
            c["target"] = r["target"]
        out.append(c)
    return out


def _statistics(cur, match_id: str) -> dict:
    cur.execute(
        """
        SELECT actor, damage_done, effective_healing, cc_applied, interrupts, dispels
        FROM match_actor_stats WHERE match_id = %s
        """,
        (match_id,),
    )
    rows = cur.fetchall()

    def actor_dict(col: str) -> dict:
        # NULL == actor absent from this stat in the ARF; sort by value desc to
        # mirror the analyzer's per_player ordering.
        present = [(r["actor"], r[col]) for r in rows if r[col] is not None]
        present.sort(key=lambda kv: -kv[1])
        return {actor: val for actor, val in present}

    cur.execute(
        """
        SELECT cooldown_usage, cooldowns_by_category, buff_uptime, debuff_uptime
        FROM match_statistics WHERE match_id = %s
        """,
        (match_id,),
    )
    nested = cur.fetchone() or {}

    return {
        "damageDone": actor_dict("damage_done"),
        "effectiveHealing": actor_dict("effective_healing"),
        "ccApplied": actor_dict("cc_applied"),
        "interrupts": actor_dict("interrupts"),
        "dispels": actor_dict("dispels"),
        "cooldownUsage": nested.get("cooldown_usage") or {},
        "cooldownsByCategory": nested.get("cooldowns_by_category") or {},
        "buffUptime": nested.get("buff_uptime") or {},
        "debuffUptime": nested.get("debuff_uptime") or {},
    }


def _mistakes(cur, match_id: str) -> list[dict]:
    cur.execute(
        """
        SELECT category, title, t, clock, severity, confidence, player, reason,
               evidence
        FROM match_mistakes WHERE match_id = %s ORDER BY idx
        """,
        (match_id,),
    )
    return [dict(r) for r in cur.fetchall()]


def load_arf(match_id: str, user_id: str) -> dict:
    """Full ARF document, reconstructed from the DB. MatchNotFound if absent
    or not owned by `user_id` (identical error either way - avoids leaking
    existence of another user's match)."""
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT arf_version, metadata, coaching_context FROM matches "
            "WHERE id = %s AND user_id = %s",
            (match_id, user_id),
        )
        head = cur.fetchone()
        if head is None:
            raise MatchNotFound(match_id)

        return {
            "version": head["arf_version"],
            "metadata": head["metadata"],
            "stateSnapshots": _state_snapshots(cur, match_id),
            "arenaEvents": _arena_events(cur, match_id),
            "castTimeline": _cast_timeline(cur, match_id),
            "mistakes": _mistakes(cur, match_id),
            "statistics": _statistics(cur, match_id),
            "coachingContext": head["coaching_context"],
        }


def load_replay(
    match_id: str, user_id: str,
    t_from: float | None = None, t_to: float | None = None
) -> dict:
    """Replay-scrubber payload (state snapshots/arena events/cast timeline plus
    the small cooldown/purge timelines), optionally windowed to [t_from, t_to]
    ARF seconds (ARCHITECTURE.md's Phase 2 "range queries backed by Timescale").

    Unlike load_arf(), the window is pushed down as a SQL `t_ms BETWEEN` clause
    on the hypertables (their partition key) instead of loading everything and
    filtering in Python - Timescale can chunk-exclude outside the range. Also
    skips mistakes/statistics entirely, since the replay view never uses them.
    """
    t_from_ms = _ms(t_from) if t_from is not None else None
    t_to_ms = _ms(t_to) if t_to is not None else None

    def in_range(entry: dict) -> bool:
        t = entry.get("t", 0)
        return (t_from is None or t >= t_from) and (t_to is None or t <= t_to)

    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT arf_version, metadata, coaching_context FROM matches "
            "WHERE id = %s AND user_id = %s",
            (match_id, user_id),
        )
        head = cur.fetchone()
        if head is None:
            raise MatchNotFound(match_id)

        ctx = head["coaching_context"] or {}
        return {
            "version": head["arf_version"],
            "metadata": head["metadata"],
            "stateSnapshots": _state_snapshots(cur, match_id, t_from_ms, t_to_ms),
            "arenaEvents": _arena_events(cur, match_id, t_from_ms, t_to_ms),
            "castTimeline": _cast_timeline(cur, match_id, t_from_ms, t_to_ms),
            # cooldown/purge timelines live in the small coaching_context JSONB
            # (tens of rows, not a hypertable) - a Python filter is plenty.
            "cooldownTimeline": [c for c in ctx.get("cooldownTimeline", []) if in_range(c)],
            "purgeTimeline": [p for p in ctx.get("purgeTimeline", []) if in_range(p)],
        }


def load_prompt(match_id: str, user_id: str) -> str | None:
    """The Stage-6 LLM prompt stored with the match, if any."""
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT prompt FROM matches WHERE id = %s AND user_id = %s",
            (match_id, user_id),
        )
        row = cur.fetchone()
        return row[0] if row else None


def save(match_id: str, doc: dict, user_id: str, prompt: str | None = None) -> None:
    """Ingest an ARF document into the DB (idempotent, replaces the match)."""
    with connection.connect() as conn:
        _ingest.load(conn, match_id, doc, prompt=prompt, user_id=user_id)


def delete(match_id: str, user_id: str) -> None:
    """Remove a match from every table. Raises MatchNotFound if absent or not
    owned by `user_id`.

    Relational children cascade off the matches row; the hypertables carry
    match_id as a plain column (no FK), so clear those explicitly — same as the
    loader's replace path.
    """
    with connection.connect() as conn, conn.cursor() as cur:
        for table in ("state_snapshots", "arena_events", "cast_timeline"):
            cur.execute(f"DELETE FROM {table} WHERE match_id = %s", (match_id,))
        cur.execute(
            "DELETE FROM matches WHERE id = %s AND user_id = %s",
            (match_id, user_id),
        )
        if cur.rowcount == 0:
            raise MatchNotFound(match_id)


def _assert_owned(cur, match_id: str, user_id: str) -> None:
    cur.execute(
        "SELECT 1 FROM matches WHERE id = %s AND user_id = %s", (match_id, user_id)
    )
    if cur.fetchone() is None:
        raise MatchNotFound(match_id)


def save_report(match_id: str, user_id: str, report: dict) -> None:
    """Cache a coaching report in match_summaries (embedding left NULL until RAG).

    kind='coaching_report'; one per match (upsert). Cascades off the match row.
    """
    with connection.connect() as conn, conn.cursor() as cur:
        _assert_owned(cur, match_id, user_id)
        cur.execute(
            """
            INSERT INTO match_summaries (match_id, kind, content)
            VALUES (%s, 'coaching_report', %s)
            ON CONFLICT (match_id, kind)
            DO UPDATE SET content = EXCLUDED.content, created_at = now()
            """,
            (match_id, json.dumps(report)),
        )


def load_report(match_id: str, user_id: str) -> dict | None:
    """The cached coaching report for a match, or None if not generated yet."""
    with connection.connect() as conn, conn.cursor() as cur:
        _assert_owned(cur, match_id, user_id)
        cur.execute(
            "SELECT content FROM match_summaries "
            "WHERE match_id = %s AND kind = 'coaching_report'",
            (match_id,),
        )
        row = cur.fetchone()
    return json.loads(row[0]) if row else None


def load_annotation(match_id: str, user_id: str) -> dict:
    """The user's review flag/notes for a match (`matches.flagged`/`notes` —
    not ARF-derived, preserved across re-ingest by `db/load_arf.py`)."""
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT flagged, notes FROM matches WHERE id = %s AND user_id = %s",
            (match_id, user_id),
        )
        row = cur.fetchone()
        if row is None:
            raise MatchNotFound(match_id)
        return {"flagged": row[0], "notes": row[1]}


def save_annotation(
    match_id: str, user_id: str, flagged: bool | None, notes: str | None
) -> dict:
    """Merge-update the review flag/notes for a match. Unset fields keep their
    current value."""
    current = load_annotation(match_id, user_id)  # also validates ownership
    if flagged is not None:
        current["flagged"] = flagged
    if notes is not None:
        current["notes"] = notes
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE matches SET flagged = %s, notes = %s "
            "WHERE id = %s AND user_id = %s",
            (current["flagged"], current["notes"], match_id, user_id),
        )
    return current


def _row_to_summary(match_id: str, row: dict) -> dict:
    meta = row["metadata"] or {}
    return {
        "id": match_id,
        "version": row["arf_version"],
        "map": meta.get("map"),
        "date": meta.get("date"),
        "time": meta.get("time"),
        "duration": meta.get("duration"),
        "bracket": meta.get("bracket"),
        "friendlyComp": meta.get("friendlyComp"),
        "enemyComp": meta.get("enemyComp"),
        "winner": meta.get("winner"),
        "players": meta.get("players", []),
        "mistakeCount": row["mistake_count"],
        "flagged": row["flagged"],
        "notes": row["notes"],
        "matchType": meta.get("matchType"),
        "mmr": meta.get("mmr"),
        "enemyMmr": meta.get("enemyMmr"),
        "rating": meta.get("rating"),
        "ratingDelta": meta.get("ratingDelta"),
    }


def summary(match_id: str, user_id: str) -> dict:
    """Lightweight match summary for list views — from metadata, no snapshots."""
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT m.arf_version, m.metadata, m.flagged, m.notes,
                   (SELECT count(*) FROM match_mistakes mm WHERE mm.match_id = m.id)
                       AS mistake_count
            FROM matches m WHERE m.id = %s AND m.user_id = %s
            """,
            (match_id, user_id),
        )
        row = cur.fetchone()
        if row is None:
            raise MatchNotFound(match_id)
    return _row_to_summary(match_id, row)


def list_summaries(user_id: str, limit: int | None = None) -> list[dict]:
    """Every (or the newest `limit`) match summaries in one query, instead of
    one round trip per match — the history/dashboard list endpoints used to
    call `summary()` per id, which made connection-open overhead (see
    connection.py's docstring) the dominant cost of a history-page load.

    Ordered by the match's own played_on/played_at_time (metadata.date/
    time), not ingested_at — upload/backfill order can differ a lot from
    play order (a batch-uploaded log, or a match re-ingested later), which
    made a `limit`-ed call (Dashboard's "recent matches") fetch the wrong
    matches entirely, not just show the right ones in the wrong order.
    NULLS LAST so a match with no parseable date (empty log) sorts to the
    end instead of jumping to the front under DESC's default NULLs-first.
    """
    query = """
        SELECT m.id, m.arf_version, m.metadata, m.flagged, m.notes,
               COALESCE(mc.mistake_count, 0) AS mistake_count
        FROM matches m
        LEFT JOIN (
            SELECT match_id, count(*) AS mistake_count
            FROM match_mistakes GROUP BY match_id
        ) mc ON mc.match_id = m.id
        WHERE m.user_id = %s
        ORDER BY m.played_on DESC NULLS LAST,
                 m.played_at_time DESC NULLS LAST,
                 m.id DESC
    """
    params: tuple = (user_id,)
    if limit is not None:
        query += " LIMIT %s"
        params = (user_id, limit)
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(query, params)
        rows = cur.fetchall()
    return [_row_to_summary(row["id"], row) for row in rows]


def stats(user_id: str) -> dict:
    """Dashboard aggregate: match count, win/loss/unknown, avg mistakes/game.

    A single live aggregate query, not a materialized/rollup table — this
    repo's match volume runs it in low-single-digit ms (matches/winner are
    plain indexed columns), so there's no staleness window to manage and
    nothing to keep in sync on ingest/delete. Revisit with a materialized
    view (REFRESH'd after ingest/delete in db/load_arf.py + store_pg.delete)
    only if this ever stops being cheap at this table's actual size.
    """
    with connection.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT
                count(*) AS total,
                count(*) FILTER (WHERE m.winner = 'Friendly') AS wins,
                count(*) FILTER (WHERE m.winner = 'Enemy') AS losses,
                count(*) FILTER (WHERE m.winner IS NULL
                                 OR m.winner NOT IN ('Friendly', 'Enemy')) AS unknown,
                COALESCE(avg(COALESCE(mc.mistake_count, 0)), 0) AS avg_mistakes
            FROM matches m
            LEFT JOIN (
                SELECT match_id, count(*) AS mistake_count
                FROM match_mistakes GROUP BY match_id
            ) mc ON mc.match_id = m.id
            WHERE m.user_id = %s
            """,
            (user_id,),
        )
        row = cur.fetchone()
    total = row["total"] or 0
    wins = row["wins"] or 0
    return {
        "total": total,
        "wins": wins,
        "losses": row["losses"] or 0,
        "unknown": row["unknown"] or 0,
        "winRate": wins / total if total else 0.0,
        "avgMistakes": float(row["avg_mistakes"] or 0),
    }
