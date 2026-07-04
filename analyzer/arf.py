"""Arena Replay Format (ARF) - versioned, serialisable replay container.

Assembles the outputs of every stage into one backwards-compatible document.
This is the long-term asset described in IMPLEMENTATION.md: high-fidelity,
deterministic, and storable (file today; Postgres/Timescale later) without the
LLM ever touching the raw log.
"""

from __future__ import annotations

from . import ARF_VERSION
from .replay import Replay
from .state import StateEngine


def _raw_event_dict(e) -> dict:
    """Compact, loss-aware view of a raw event for the ARF combatLog section."""
    d = {"line": e.line_no, "t": round(e.t, 3), "event": e.subevent}
    if e.src_name:
        d["source"] = e.src_name.split("-")[0]
    if e.dst_name and e.dst_name != "nil":
        d["target"] = e.dst_name.split("-")[0]
    if e.spell_name:
        d["spell"] = e.spell_name
        d["spellId"] = e.spell_id
    if e.advanced and e.advanced.hp is not None:
        d["hp"] = round(e.advanced.hp)
    if e.advanced and e.advanced.x is not None:
        d["pos"] = [round(e.advanced.x, 1), round(e.advanced.y, 1)]
    if e.amount is not None:
        d["amount"] = e.amount
    if e.aura_type:
        d["auraType"] = e.aura_type
    return d


def _clock(t: float) -> str:
    s = max(0, int(round(t)))
    return f"{s // 60}:{s % 60:02d}"


def _cast_timeline(replay: Replay) -> list[dict]:
    """Every player spell cast (SPELL_CAST_SUCCESS), gate-open onward.

    This is the full per-player ability timeline the Replay matrix renders -
    everything from Lifebloom to Fear. White melee swings are SWING_* events, so
    filtering to SPELL_CAST_SUCCESS naturally excludes auto-attacks. Pets are
    omitted (they have no player column in the matrix).
    """
    out = []
    for e in replay.events:
        if e.subevent != "SPELL_CAST_SUCCESS":
            continue
        p = replay.players.get(e.src_guid)
        if p is None or e.t is None or e.t < 0:
            continue
        entry = {
            "t": round(e.t, 1),
            "clock": _clock(e.t),
            "player": p.name,
            "team": p.team,
            "spell": e.spell_name,
            "spellId": e.spell_id,
        }
        tgt_player = replay.players.get(e.dst_guid)
        if tgt_player is not None:
            entry["target"] = tgt_player.name
        elif e.dst_name and e.dst_name != "nil":
            entry["target"] = e.dst_name.split("-", 1)[0]
        out.append(entry)
    return out


def build_arf(replay: Replay, engine: StateEngine, arena_events: list[dict],
              mistakes: list[dict], statistics: dict, context: dict,
              include_raw: bool = False) -> dict:
    doc = {
        "version": ARF_VERSION,
        "metadata": replay.metadata(),
        "stateSnapshots": engine.snapshots,
        "arenaEvents": arena_events,
        "castTimeline": _cast_timeline(replay),
        "mistakes": mistakes,
        "statistics": statistics,
        "coachingContext": context,
    }
    # Raw combat log is optional in the file (large); off by default but the
    # source of truth is always the original .txt on disk.
    if include_raw:
        doc["combatLog"] = [_raw_event_dict(e) for e in replay.events]
    return doc
