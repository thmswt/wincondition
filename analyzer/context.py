"""Stage 5 - Coaching Context Builder (and the Stage 6 LLM prompt).

The LLM only ever sees the structured output of this stage - never the raw
combat log. We assemble: match summary, the important events timeline, detected
mistakes, positive plays, statistics, and a slot for retrieved matchup
knowledge (RAG). Then we render the exact coaching prompt from
IMPLEMENTATION.md around that context.
"""

from __future__ import annotations

import json
from pathlib import Path

from .replay import Replay
from .state import StateEngine

_PROMPT_TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "PROMPT_TEMPLATE.md"
# Markers must sit alone on their own line: the doc's intro prose also
# mentions the marker text (in backticks) once, so a bare substring search
# would match that description instead of the real delimiter.
_PROMPT_START = "\n<!-- PROMPT START -->\n"
_PROMPT_END = "\n<!-- PROMPT END -->\n"


def _fmt(t: float) -> str:
    m, s = divmod(int(t), 60)
    return f"{m}:{s:02d}"


def build_positive_plays(replay: Replay, arena_events: list[dict]) -> list[dict]:
    friendly = {p.name for p in replay.friendly_players()}
    positives = []
    for e in arena_events:
        if e["type"] == "TRINKET_USED" and e.get("team") == "enemy":
            positives.append({"t": e["t"], "clock": _fmt(e["t"]),
                              "text": f"Forced {e['player']}'s {e['spell']}"})
        elif e["type"] == "CC_CHAIN" and set(e["by"]) & friendly and e["count"] >= 2:
            positives.append({"t": e["t"], "clock": _fmt(e["t"]),
                              "text": (f"Cross CC on {e['target']}: "
                                       f"{' -> '.join(e['spells'])}")})
        elif e["type"] == "INTERRUPT" and e["source"] in friendly:
            positives.append({"t": e["t"], "clock": _fmt(e["t"]),
                              "text": (f"{e['source']} interrupted "
                                       f"{e['interrupted'] or 'a cast'} on "
                                       f"{e['target']}")})
        elif e["type"] == "DRINK_STOP" and e["player"] not in friendly:
            positives.append({"t": e["t"], "clock": _fmt(e["t"]),
                              "text": f"Stopped {e['player']}'s drink"})
        elif e["type"] == "TREMOR_CLEANSE" and e["team"] == "friendly":
            positives.append({"t": e["t"], "clock": _fmt(e["t"]),
                              "text": (f"{e['shaman']}'s Tremor Totem cleansed "
                                       f"{e['spell']} off {e['target']}")})

    # Defensive trades: a major enemy offensive/CC cooldown aimed at a
    # friendly answered with a defensive/trinket within a few seconds.
    responses: dict[str, list[float]] = {}
    for e in arena_events:
        if e["type"] == "TRINKET_USED" and e.get("player") in friendly:
            responses.setdefault(e["player"], []).append(e["t"])
        elif (e["type"] == "COOLDOWN_USED" and e.get("category") == "defensive"
              and e.get("player") in friendly):
            responses.setdefault(e["player"], []).append(e["t"])
    for e in arena_events:
        if e["type"] != "COOLDOWN_USED" or not e.get("major"):
            continue
        if e.get("team") != "enemy" or e.get("category") not in ("offensive", "cc"):
            continue
        target = e.get("target")
        if target not in friendly:
            continue
        if any(e["t"] <= t <= e["t"] + 4.0 for t in responses.get(target, [])):
            positives.append({"t": e["t"], "clock": _fmt(e["t"]),
                              "text": f"{target} traded a defensive for "
                                      f"{e['player']}'s {e['spell']}"})

    # Line-of-sight blocks are frequent - aggregate per enemy caster instead
    # of one entry per blocked cast.
    los_hits: dict[str, list[float]] = {}
    for e in arena_events:
        if e["type"] == "LOS_BLOCKED" and e.get("team") == "enemy":
            los_hits.setdefault(e["player"], []).append(e["t"])
    for player, ts in los_hits.items():
        if len(ts) < 5:
            continue
        positives.append({"t": min(ts), "clock": _fmt(min(ts)),
                          "text": f"Held line of sight against {player} "
                                  f"({len(ts)} blocked casts)"})

    positives.sort(key=lambda p: p["t"])
    return positives


def build_important_events(arena_events: list[dict], limit: int = 30) -> list[dict]:
    # Cooldowns get their own dedicated track (build_cooldown_timeline) so they
    # don't crowd out the match narrative here.
    priority = {"DEATH": 0, "KILL_WINDOW": 1, "TRINKET_USED": 2,
                "OUT_OF_MANA": 3, "CC_INTO_IMMUNITY": 4, "CC_INTO_DR": 5,
                "CC_CHAIN": 6, "INTERRUPT": 7, "DISPEL": 8}
    ranked = sorted(arena_events, key=lambda e: priority.get(e["type"], 9))
    chosen = []
    for e in ranked:
        if not _timeline_worthy(e):
            continue
        chosen.append(e)
        if len(chosen) >= limit:
            break
    chosen.sort(key=lambda e: e["t"])
    return [{"t": e["t"], "clock": e["clock"], "text": _describe(e)} for e in chosen]


def _timeline_worthy(e: dict) -> bool:
    t = e["type"]
    if t in ("DRINK_START", "DRINK_STOP"):
        return False
    # Totem lifespans and Tremor cleanse/miss detections have their own
    # dedicated surfaces (statistics.totemUptime, positivePlays, mistakes) -
    # a totem drop every 30-120s per slot would otherwise flood the timeline.
    if t in ("TOTEM", "TREMOR_CLEANSE", "TREMOR_MISSED"):
        return False
    # LoS blocks are frequent (can be dozens per match) - aggregated summaries
    # live in positivePlays/mistakes instead of one line per blocked cast.
    if t == "LOS_BLOCKED":
        return False
    # A drain mirror produces dozens of shallow dips; only the dangerous ones.
    if t == "KILL_WINDOW":
        return e["lowestHp"] <= 22 or e["healerCCdAtStart"]
    # Half-DR CC is normal chaining; only deep DR is timeline-worthy.
    if t == "CC_INTO_DR":
        return e["drLevel"] in ("quarter", "immune")
    # Cooldowns live on their own track, not in the narrative timeline.
    if t == "COOLDOWN_USED":
        return False
    # Of the many dispels, surface only those that ate a real cooldown/buff.
    if t == "DISPEL":
        return e.get("removedCooldown", False)
    return True


def build_cooldown_timeline(arena_events: list[dict]) -> list[dict]:
    """Chronological track of notable cooldown usage (both teams)."""
    out = []
    for e in arena_events:
        if e["type"] == "COOLDOWN_USED" and e.get("major"):
            out.append({"t": e["t"], "clock": e["clock"], "player": e["player"],
                        "team": e["team"], "spell": e["spell"],
                        "target": e.get("target"), "category": e["category"]})
    out.sort(key=lambda c: c["t"])
    return out


def build_purge_timeline(arena_events: list[dict], replay) -> list[dict]:
    """Chronological track of dispels/purges that removed a cooldown buff.

    Each entry lists the *other* buffs active on the target at the moment of
    the purge (`otherBuffs`) so a coach can see whether the cooldown was naked
    (easy/likely to be purged) or buffered by other dispellable buffs that
    dilute the purge. Forms/tracking/stealth are excluded - they can't be
    purged so they don't reduce the risk.
    """
    from . import spells

    purges = [e for e in arena_events
              if e["type"] == "DISPEL" and e.get("removedCooldown")]
    if not purges:
        return []

    # Resolve each purge to a target GUID + query time, sorted chronologically.
    queries = []
    for e in purges:
        p = replay.player_by_name(e["target"]) if e["target"] else None
        queries.append({"event": e, "guid": p.guid if p else None, "t": e["t"]})
    order = sorted(range(len(queries)), key=lambda i: queries[i]["t"])

    # One pass over the log, tracking each player's active buffs; snapshot the
    # target's buff set just before the first event *after* the purge time
    # (so the just-removed buff is already gone -> we report the others).
    active: dict[str, set] = {}
    captured: dict[int, set] = {}
    qi = 0
    for ev in replay.events:
        while qi < len(order) and ev.t > queries[order[qi]]["t"]:
            qidx = order[qi]
            captured[qidx] = set(active.get(queries[qidx]["guid"], ()))
            qi += 1
        if ev.dst_guid.startswith("Player-") and ev.spell_name:
            if ev.subevent == "SPELL_AURA_APPLIED" and ev.aura_type == "BUFF":
                active.setdefault(ev.dst_guid, set()).add(ev.spell_name)
            elif ev.subevent == "SPELL_AURA_REMOVED":
                active.get(ev.dst_guid, set()).discard(ev.spell_name)
    while qi < len(order):
        qidx = order[qi]
        captured[qidx] = set(active.get(queries[qidx]["guid"], ()))
        qi += 1

    out = []
    for i, q in enumerate(queries):
        e = q["event"]
        buffs = captured.get(i, set())
        others = sorted(b for b in buffs
                        if b != e["removed"] and spells.is_dispellable_buff(b))
        out.append({"t": e["t"], "clock": e["clock"], "source": e["source"],
                    "target": e["target"], "removed": e["removed"],
                    "otherBuffs": others})
    out.sort(key=lambda c: c["t"])
    return out


def _describe(e: dict) -> str:
    t = e["type"]
    if t == "DEATH":
        return f"{e['player']} died ({e['team']})"
    if t == "KILL_WINDOW":
        return (f"{e['target']} dropped to {e['lowestHp']}%"
                + (" (healer CC'd)" if e["healerCCdAtStart"] else ""))
    if t == "TRINKET_USED":
        return f"{e['player']} used {e['spell']}"
    if t == "OUT_OF_MANA":
        return f"{e['player']} out of mana"
    if t == "CC_INTO_IMMUNITY":
        return (f"{e['source']} {e['spell']} on immune {e['target']} "
                f"({e['immunity']}) - wasted")
    if t == "CC_INTO_DR":
        return f"{e['source']} {e['spell']} on {e['target']} into {e['drLevel']} DR"
    if t == "CC_CHAIN":
        return f"CC chain on {e['target']}: {' -> '.join(e['spells'])}"
    if t == "INTERRUPT":
        return f"{e['source']} interrupted {e['interrupted'] or 'cast'} on {e['target']}"
    if t == "COOLDOWN_USED":
        return f"{e['player']} used {e['spell']} ({e['category']} CD)"
    if t == "DISPEL":
        verb = "purged" if e.get("removedCooldown") else "dispelled"
        return f"{e['source']} {verb} {e['removed'] or 'a buff'} off {e['target']}"
    return t


def build_context(replay: Replay, engine: StateEngine, arena_events: list[dict],
                  mistakes: list[dict], statistics: dict,
                  matchup_knowledge: list[str] | None = None) -> dict:
    meta = replay.metadata()
    return {
        "match": {
            "matchup": f"{replay.friendly_comp} vs {replay.enemy_comp}",
            "map": meta["map"],
            "length": _fmt(replay.duration),
            "winner": replay.winner,
            "bracket": meta["bracket"],
            "players": meta["players"],
        },
        "importantEvents": build_important_events(arena_events),
        "cooldownTimeline": build_cooldown_timeline(arena_events),
        "purgeTimeline": build_purge_timeline(arena_events, replay),
        "detectedMistakes": mistakes,
        "positivePlays": build_positive_plays(replay, arena_events),
        "statistics": statistics,
        "matchupKnowledge": matchup_knowledge or [],
    }


def _load_prompt_template() -> str:
    """Load the Stage 6 prompt from PROMPT_TEMPLATE.md (repo root).

    That file is the source of truth for the prompt text; only the slice
    between the PROMPT START/END markers is sent to the model.
    """
    text = _PROMPT_TEMPLATE_PATH.read_text(encoding="utf-8")
    start = text.index(_PROMPT_START) + len(_PROMPT_START)
    end = text.index(_PROMPT_END)
    return text[start:end].strip("\n")


def _llm_payload(context: dict) -> dict:
    """Curated subset of the coaching context the model actually sees.

    Mistakes and positive plays keep their full detail (reason/evidence,
    text) rather than being reduced to titles: PROMPT_TEMPLATE.md instructs
    the model not to restate/renumber them, but it needs the evidence to
    cite as grounding for higher-level strategic points (cooldown trades,
    missed opportunities, the turning point) and to give credit accurately.
    """
    return {
        "match": context.get("match"),
        "statistics": context.get("statistics"),
        "cooldownTimeline": context.get("cooldownTimeline"),
        "purgeTimeline": context.get("purgeTimeline"),
        "importantEvents": context.get("importantEvents"),
        "detectedMistakes": context.get("detectedMistakes", []),
        "positivePlays": context.get("positivePlays", []),
        "matchupKnowledge": context.get("matchupKnowledge") or [],
    }


def build_llm_prompt(context: dict) -> str:
    payload = _llm_payload(context)
    template = _load_prompt_template()
    return template.replace("{{MATCH_DATA}}",
                            json.dumps(payload, indent=2, ensure_ascii=False))
