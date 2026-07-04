"""Stage 4 - Mistake Detection.

Mistakes are produced *here*, deterministically, never by the LLM. Each rule
turns observed state/arena-events into a mistake with a category, severity,
confidence and concrete evidence (timestamps + what happened). Heuristic rules
carry lower confidence so the coaching layer can weight them honestly.

By default we judge the *friendly* team (the player being coached); rules that
read enemy state do so only to establish context (e.g. a missed kill window).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .replay import Replay
from .state import StateEngine


SEV = {"low": 1, "medium": 2, "high": 3}


@dataclass
class Mistake:
    category: str        # Defensive | Offensive | Positioning | Resource | Mechanical
    title: str
    t: float
    severity: str        # low | medium | high
    confidence: float    # 0..1
    player: Optional[str] = None
    reason: str = ""
    evidence: list = field(default_factory=list)

    def to_dict(self) -> dict:
        m, s = divmod(int(self.t), 60)
        return {"category": self.category, "title": self.title,
                "t": round(self.t, 1), "clock": f"{m}:{s:02d}",
                "severity": self.severity, "confidence": self.confidence,
                "player": self.player, "reason": self.reason,
                "evidence": self.evidence}


def _friendly_names(replay: Replay) -> set[str]:
    return {p.name for p in replay.friendly_players()}


def _snapshot_at(engine: StateEngine, t: float) -> Optional[dict]:
    best = None
    for snap in engine.snapshots:
        if snap["t"] <= t:
            best = snap
        else:
            break
    return best


# --- rules ------------------------------------------------------------------
def rule_cc_into_dr(replay, engine, arena_events, friendly):
    """Wasted CC = CC cast into *quarter/immune* DR.

    Re-applying into HALF DR is normal, optimal CC chaining (you re-fear as DR
    decays) and is deliberately ignored. We also aggregate repeats by
    (player, category) into one finding instead of spamming one per cast.
    """
    groups: dict[tuple, list[dict]] = {}
    for e in arena_events:
        if e["type"] != "CC_INTO_DR" or e["source"] not in friendly:
            continue
        if e["drLevel"] not in ("quarter", "immune"):
            continue
        groups.setdefault((e["source"], e["category"]), []).append(e)

    out = []
    for (player, category), items in groups.items():
        immune = sum(1 for i in items if i["drLevel"] == "immune")
        n = len(items)
        sample = ", ".join(f"{i['clock']} {i['spell']}->{i['target']}"
                           for i in items[:4])
        out.append(Mistake(
            category="Mechanical",
            title=f"Wasted {category} CC into deep DR ({n}x)",
            t=items[0]["t"],
            severity="high" if immune else "medium",
            confidence=0.8,
            player=player,
            reason=(f"{player} applied {category} CC {n} time(s) at quarter/immune "
                    f"DR ({immune} fully immune) - the CC barely lands or is "
                    f"wasted. Bank it for a real setup instead. e.g. {sample}."),
            evidence=items))
    return out


def rule_cc_into_immunity(replay, engine, arena_events, friendly):
    """CC thrown onto an immune target - the CC is fully wasted, not just DR'd.

    Aggregated per (player, immunity) so repeats become one finding.
    """
    groups: dict[tuple, list[dict]] = {}
    for e in arena_events:
        if e["type"] != "CC_INTO_IMMUNITY" or e["source"] not in friendly:
            continue
        groups.setdefault((e["source"], e["immunity"]), []).append(e)

    out = []
    for (player, immunity), items in groups.items():
        n = len(items)
        times = "once" if n == 1 else f"{n} times"
        sample = ", ".join(f"{i['clock']} {i['spell']}->{i['target']}"
                           for i in items[:4])
        out.append(Mistake(
            category="Mechanical",
            title=f"CC into immunity ({immunity})" + (f" x{n}" if n > 1 else ""),
            t=items[0]["t"], severity="high", confidence=0.85,
            player=player,
            reason=(f"{player} cast CC on a target already immune via "
                    f"'{immunity}' {times} - the CC is wasted entirely (e.g. "
                    f"Fear/Bash into Cyclone or a stun into Ice Block). Wait out "
                    f"the immunity or retarget. e.g. {sample}."),
            evidence=items))
    return out


def rule_broke_own_cc(replay, engine, friendly):
    out = []
    for ev in replay.events:
        if ev.subevent not in ("SPELL_AURA_BROKEN", "SPELL_AURA_BROKEN_SPELL"):
            continue
        breaker = ev.src_name.split("-")[0]
        if breaker not in friendly:
            continue
        from . import spells
        if not spells.cc_info(ev.spell_name):
            continue
        out.append(Mistake(
            category="Mechanical",
            title=f"Broke own {ev.spell_name}",
            t=ev.t, severity="medium", confidence=0.7,
            player=breaker,
            reason=(f"{breaker} broke {ev.spell_name} on "
                    f"{ev.dst_name.split('-')[0]} early (likely cleave/DoT damage), "
                    "cutting the crowd control short."),
            evidence=[{"t": round(ev.t, 1), "spell": ev.spell_name,
                       "target": ev.dst_name.split("-")[0]}]))
    return out


def rule_early_trinket(replay, engine, arena_events, friendly):
    out = []
    for e in arena_events:
        if e["type"] != "TRINKET_USED" or e.get("player") not in friendly:
            continue
        snap = _snapshot_at(engine, e["t"])
        ps = snap["players"].get(e["player"]) if snap else None
        if not ps:
            continue
        hp = ps.get("hp", 100)
        # Heuristic: high HP and no active CC implies no lethal threat to escape.
        if hp >= 70 and not ps.get("cc"):
            out.append(Mistake(
                category="Defensive",
                title="Trinket used with no lethal threat",
                t=e["t"], severity="medium", confidence=0.45,
                player=e["player"],
                reason=(f"{e['player']} used {e['spell']} at {hp:.0f}% HP with no "
                        "active stun/CC - a trinket spent without a kill threat "
                        "leaves the next hard CC unanswered."),
                evidence=[e, {"hpAtUse": round(hp)}]))
    return out


def rule_missed_kill_window(replay, engine, arena_events, friendly):
    deaths = [e for e in arena_events if e["type"] == "DEATH"]
    out = []
    for e in arena_events:
        if e["type"] != "KILL_WINDOW" or e["team"] != "enemy":
            continue
        if not e["healerCCdAtStart"] or e["lowestHp"] > 25:
            continue
        # Did the enemy actually die during / just after the window?
        killed = any(d["team"] == "enemy" and e["t"] <= d["t"] <= e["end"] + 3
                     for d in deaths)
        if killed:
            continue
        out.append(Mistake(
            category="Offensive",
            title="Missed kill window",
            t=e["t"], severity="high", confidence=0.5,
            player=None,
            reason=(f"{e['target']} dropped to {e['lowestHp']}% with their healer "
                    f"CC'd (until ~{e['end']:.0f}s) but survived - the kill was "
                    "available and not closed out."),
            evidence=[e]))
    return out


def rule_mana_war(replay, engine, arena_events):
    """In a drain/attrition mirror, what matters is the *decisive* mana state.

    Transient early dips (Life Tap, a quick drink) are meaningless. We compare
    the two teams' average mana over the ~120s leading into the first friendly
    death; if our side was clearly starved while the enemy had resources, the
    mana war was lost - and that is what decided the game.
    """
    deaths = [e for e in arena_events if e["type"] == "DEATH"
              and e["team"] == "friendly"]
    if not deaths or replay.winner != "Enemy":
        return []
    death_t = min(d["t"] for d in deaths)
    lo, hi = death_t - 120, death_t

    friendly = {p.name for p in replay.friendly_players()}
    fr_samples, en_samples = [], []
    for snap in engine.snapshots:
        if not (lo <= snap["t"] <= hi):
            continue
        for name, ps in snap["players"].items():
            mana = ps.get("manaPct")
            if mana is None or not ps["alive"]:
                continue
            (fr_samples if name in friendly else en_samples).append(mana)
    if not fr_samples or not en_samples:
        return []
    fr_avg = sum(fr_samples) / len(fr_samples)
    en_avg = sum(en_samples) / len(en_samples)
    if fr_avg >= en_avg - 12:
        return []  # mana was even-ish; not the deciding factor
    m, s = divmod(int(death_t), 60)
    return [Mistake(
        category="Resource", title="Lost the mana war",
        t=lo if lo > 0 else 0.0, severity="high", confidence=0.6,
        player=None,
        reason=(f"Over the 2 minutes before the first death ({m}:{s:02d}), the "
                f"friendly side averaged {fr_avg:.0f}% mana vs the enemy's "
                f"{en_avg:.0f}%. Falling behind on mana in a drain mirror loses the "
                "attrition - manage Life Tap, drink windows and dispels more "
                "efficiently."),
        evidence=[{"friendlyAvgManaPct": round(fr_avg),
                   "enemyAvgManaPct": round(en_avg),
                   "window": [round(max(lo, 0)), round(hi)]}])]


def detect_mistakes(replay: Replay, engine: StateEngine,
                    arena_events: list[dict]) -> list[dict]:
    friendly = _friendly_names(replay)
    mistakes: list[Mistake] = []
    mistakes += rule_cc_into_immunity(replay, engine, arena_events, friendly)
    mistakes += rule_cc_into_dr(replay, engine, arena_events, friendly)
    mistakes += rule_broke_own_cc(replay, engine, friendly)
    mistakes += rule_early_trinket(replay, engine, arena_events, friendly)
    mistakes += rule_missed_kill_window(replay, engine, arena_events, friendly)
    mistakes += rule_mana_war(replay, engine, arena_events)
    mistakes.sort(key=lambda m: (-SEV[m.severity], -m.confidence, m.t))
    return [m.to_dict() for m in mistakes]
