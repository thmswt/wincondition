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

_DAMAGE_TYPES = ("SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE", "RANGE_DAMAGE",
                 "SWING_DAMAGE", "DAMAGE_SHIELD", "DAMAGE_SPLIT")


def _fmt(t: float) -> str:
    m, s = divmod(int(t), 60)
    return f"{m}:{s:02d}"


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


def rule_wasted_trinket(replay, engine, arena_events, friendly):
    """Trinket popped when there wasn't a real lethal-CC threat to escape:
    either no CC was even active (nothing to answer), or the active CC was
    already DR-reduced (so its remaining duration was short anyway) - the
    taxonomy's "Wasted PvP Trinket" (db/files/mistakes/mistakes.md)."""
    dr_by_target: dict[str, list[dict]] = {}
    for e in arena_events:
        if e["type"] == "CC_INTO_DR":
            dr_by_target.setdefault(e["target"], []).append(e)

    out = []
    for e in arena_events:
        if e["type"] != "TRINKET_USED" or e.get("player") not in friendly:
            continue
        snap = _snapshot_at(engine, e["t"])
        ps = snap["players"].get(e["player"]) if snap else None
        if not ps:
            continue
        hp = ps.get("hp", 100)
        cc = ps.get("cc") or []

        # Case 1: no active CC at all and healthy - nothing to escape.
        if hp >= 70 and not cc:
            out.append(Mistake(
                category="Defensive",
                title="Wasted PvP Trinket",
                t=e["t"], severity="medium", confidence=0.45,
                player=e["player"],
                reason=(f"{e['player']} used {e['spell']} at {hp:.0f}% HP with no "
                        "active stun/CC - a trinket spent without a kill threat "
                        "leaves the next hard CC unanswered."),
                evidence=[e, {"hpAtUse": round(hp)}]))
            continue

        # Case 2: trinketed out of CC that was already DR-reduced (half/quarter
        # duration) and about to fall off on its own anyway.
        if cc:
            recent = [d for d in dr_by_target.get(e["player"], []) if d["t"] <= e["t"]]
            last = max(recent, key=lambda d: d["t"], default=None)
            if last and last["drLevel"] in ("half", "quarter") and e["t"] - last["t"] < 6.0:
                out.append(Mistake(
                    category="Defensive",
                    title="Wasted PvP Trinket",
                    t=e["t"], severity="medium", confidence=0.4,
                    player=e["player"],
                    reason=(f"{e['player']} trinketed out of {last['spell']} at "
                            f"{last['drLevel']} DR - it was already about to fall "
                            "off on its own."),
                    evidence=[e, last]))
    return out


def rule_late_trinket(replay, engine, arena_events, friendly):
    """Trinket popped essentially too late to matter - used within a few
    seconds of the same player's death."""
    deaths = {d["player"]: d["t"] for d in arena_events if d["type"] == "DEATH"}
    out = []
    for e in arena_events:
        if e["type"] != "TRINKET_USED" or e.get("player") not in friendly:
            continue
        player = e["player"]
        death_t = deaths.get(player)
        if death_t is None or death_t < e["t"]:
            continue
        gap = death_t - e["t"]
        if gap > 3.0:
            continue
        out.append(Mistake(
            category="Defensive",
            title="Late PvP Trinket",
            t=e["t"], severity="high", confidence=0.55,
            player=player,
            reason=(f"{player} used {e['spell']} only {gap:.1f}s before dying - "
                    "the trinket didn't create enough of a window to survive. "
                    "Trinket the setup, not the kill shot."),
            evidence=[e, {"diedAt": round(death_t, 1)}]))
    return out


def rule_missed_trinket(replay, engine, arena_events, friendly):
    """Died while under CC without ever popping an available trinket."""
    from . import spells

    trinket_uses: dict[str, list[float]] = {}
    for e in arena_events:
        if e["type"] == "TRINKET_USED" and e.get("player") in friendly:
            trinket_uses.setdefault(e["player"], []).append(e["t"])

    out = []
    for e in arena_events:
        if e["type"] != "DEATH" or e["team"] != "friendly":
            continue
        player = e["player"]
        snap = _snapshot_at(engine, e["t"])
        ps = snap["players"].get(player) if snap else None
        if not ps or not ps.get("cc"):
            continue
        uses = trinket_uses.get(player, [])
        last_use = max((u for u in uses if u <= e["t"]), default=None)
        available = (last_use is None
                     or (e["t"] - last_use) >= spells.TRINKET_COOLDOWN_SECONDS)
        if not available:
            continue
        out.append(Mistake(
            category="Defensive",
            title="Missed Trinket",
            t=e["t"], severity="high", confidence=0.6,
            player=player,
            reason=(f"{player} died while affected by {', '.join(ps['cc'])} with "
                    "PvP Trinket available and unused."),
            evidence=[e, {"ccAtDeath": ps["cc"]}]))
    return out


def _defensive_uses(arena_events, friendly):
    """Every friendly defensive-category cooldown use, trinket included, as
    (t, player, spell) triples sorted by time."""
    out = []
    for e in arena_events:
        if e["type"] == "COOLDOWN_USED" and e.get("category") == "defensive" \
                and e.get("player") in friendly:
            out.append((e["t"], e["player"], e["spell"]))
        elif e["type"] == "TRINKET_USED" and e.get("player") in friendly:
            out.append((e["t"], e["player"], e["spell"]))
    out.sort()
    return out


def rule_defensive_cooldown_overlap(replay, engine, arena_events, friendly):
    """Multiple major defensives (or trinket) committed by the same player in
    a tight window - only one was likely needed to survive the burst."""
    uses = _defensive_uses(arena_events, friendly)
    out = []
    i = 0
    while i < len(uses):
        t0, player, spell0 = uses[i]
        group = [(t0, spell0)]
        j = i + 1
        while j < len(uses) and uses[j][1] == player and uses[j][0] - t0 <= 4.0:
            group.append((uses[j][0], uses[j][2]))
            j += 1
        if len(group) >= 2:
            spells_used = " + ".join(s for _, s in group)
            out.append(Mistake(
                category="Defensive",
                title="Defensive Cooldown Overlap",
                t=t0, severity="high", confidence=0.55,
                player=player,
                reason=(f"{player} used {len(group)} defensives within "
                        f"{group[-1][0] - t0:.1f}s ({spells_used}) - stacking "
                        "them wastes cooldowns that could have covered a "
                        "second burst window."),
                evidence=[{"t": round(t, 1), "spell": s} for t, s in group]))
            i = j
        else:
            i += 1
    return out


def rule_wasted_defensive_cooldown(replay, engine, arena_events, friendly):
    """A defensive burned at high HP with no active CC - no real threat to
    answer, so it won't be there for the next actual burst. Aggregated per
    player: a defensive-heavy class (e.g. Warlock's Shadow Ward) can trip
    this many times in one match, and each is the same shape of mistake."""
    hits: dict[str, list[dict]] = {}
    for e in arena_events:
        if e["type"] != "COOLDOWN_USED" or e.get("category") != "defensive":
            continue
        if e.get("player") not in friendly:
            continue
        snap = _snapshot_at(engine, e["t"])
        ps = snap["players"].get(e["player"]) if snap else None
        if not ps:
            continue
        hp = ps.get("hp", 100)
        if hp >= 80 and not ps.get("cc"):
            hits.setdefault(e["player"], []).append(
                {"t": e["t"], "clock": e["clock"], "spell": e["spell"],
                 "hpAtUse": round(hp)})

    out = []
    for player, items in hits.items():
        n = len(items)
        sample = ", ".join(f"{i['clock']} {i['spell']} ({i['hpAtUse']}%)"
                           for i in items[:4])
        out.append(Mistake(
            category="Defensive",
            title=f"Wasted Defensive Cooldown ({n}x)" if n > 1
                  else "Wasted Defensive Cooldown",
            t=items[0]["t"], severity="medium", confidence=0.45,
            player=player,
            reason=(f"{player} used a defensive at high HP with no active CC "
                    f"{n} time(s) - no real pressure to answer, so the "
                    f"cooldown wasn't there for the next real burst. "
                    f"e.g. {sample}."),
            evidence=items))
    return out


def rule_late_defensive_cooldown(replay, engine, arena_events, friendly):
    """Defensive activated essentially at the moment of death - too late to
    change the outcome."""
    deaths = {d["player"]: d["t"] for d in arena_events if d["type"] == "DEATH"}
    out = []
    for e in arena_events:
        if e["type"] != "COOLDOWN_USED" or e.get("category") != "defensive":
            continue
        player = e.get("player")
        if player not in friendly:
            continue
        death_t = deaths.get(player)
        if death_t is None or death_t < e["t"]:
            continue
        gap = death_t - e["t"]
        if gap > 2.0:
            continue
        out.append(Mistake(
            category="Defensive",
            title="Late Defensive Cooldown",
            t=e["t"], severity="high", confidence=0.55,
            player=player,
            reason=(f"{player} activated {e['spell']} only {gap:.1f}s before "
                    "dying - it was already too late to change the outcome."),
            evidence=[e, {"diedAt": round(death_t, 1)}]))
    return out


def rule_unused_defensive_cooldown(replay, engine, arena_events, friendly):
    """Died without ever using a single defensive cooldown from their kit,
    despite having one (a known defensive spell for their class)."""
    from . import classes as classes_mod, spells

    used_defensive: set[str] = {
        e["player"] for e in arena_events
        if e["type"] == "COOLDOWN_USED" and e.get("category") == "defensive"
        and e.get("player") in friendly
    }
    out = []
    for e in arena_events:
        if e["type"] != "DEATH" or e["team"] != "friendly":
            continue
        player = e["player"]
        if player in used_defensive:
            continue
        p = replay.player_by_name(player)
        cls = p.cls if p else None
        spec = p.spec if p else None
        kit = [s for s in classes_mod.cooldown_kit(cls, spec)
               if (info := spells.cooldown_info(s)) and info["category"] == "defensive"]
        if not kit:
            continue
        out.append(Mistake(
            category="Defensive",
            title="Unused Defensive Cooldown",
            t=e["t"], severity="high", confidence=0.5,
            player=player,
            reason=(f"{player} died without using a single defensive cooldown "
                    f"this match ({', '.join(kit)} available)."),
            evidence=[e, {"availableKit": kit}]))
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


def rule_offensive_into_defensives(replay, engine, arena_events, friendly):
    """Major offensive cooldown committed while the enemy team already had an
    immunity or defensive cooldown buff active.

    A proxy check: cooldown events don't carry an exact cast target, so this
    looks at the whole enemy team rather than the precise victim - bursting
    while the enemy side is defensively buffed wastes the cooldown either way.
    Aggregated per player so repeats become one finding.
    """
    from . import spells

    enemy = {p.name for p in replay.players.values() if p.team == "enemy"}
    hits: dict[str, list[dict]] = {}
    for e in arena_events:
        if e["type"] != "COOLDOWN_USED" or e.get("category") != "offensive":
            continue
        if e.get("player") not in friendly or not e.get("major"):
            continue
        snap = _snapshot_at(engine, e["t"])
        if not snap:
            continue
        defended = []
        for name in enemy:
            ps = snap["players"].get(name)
            if not ps:
                continue
            for buff in ps.get("buffs", []):
                if spells.immunity_scope(buff) or spells.is_cooldown_buff(buff):
                    defended.append(f"{name} ({buff})")
        if not defended:
            continue
        hits.setdefault(e["player"], []).append(
            {"t": e["t"], "clock": e["clock"], "spell": e["spell"],
             "enemyDefensives": defended})

    out = []
    for player, items in hits.items():
        n = len(items)
        sample = ", ".join(f"{i['clock']} {i['spell']}" for i in items[:4])
        out.append(Mistake(
            category="Offensive",
            title=f"Offensive Cooldown Into Defensives ({n}x)" if n > 1
                  else "Offensive Cooldown Into Defensives",
            t=items[0]["t"], severity="medium", confidence=0.4,
            player=player,
            reason=(f"{player} committed a major cooldown while the enemy had "
                    f"an active defensive up {n} time(s) - the burst window "
                    f"was already defended. e.g. {sample}."),
            evidence=items))
    return out


def rule_missed_offensive_cooldown(replay, engine, arena_events, friendly):
    """A real kill window existed (enemy low HP, healer CC'd) but no friendly
    offensive cooldown was committed to close it out."""
    out = []
    for e in arena_events:
        if e["type"] != "KILL_WINDOW" or e["team"] != "enemy":
            continue
        if not e["healerCCdAtStart"] or e["lowestHp"] > 30:
            continue
        used = any(
            c["type"] == "COOLDOWN_USED" and c.get("category") == "offensive"
            and c.get("player") in friendly and e["t"] <= c["t"] <= e["end"]
            for c in arena_events)
        if used:
            continue
        out.append(Mistake(
            category="Offensive",
            title="Missed Offensive Cooldown",
            t=e["t"], severity="medium", confidence=0.45,
            player=None,
            reason=(f"{e['target']} was at {e['lowestHp']}% with their healer "
                    "CC'd, but no friendly offensive cooldown was used to "
                    "close out the kill."),
            evidence=[e]))
    return out


def rule_missed_cross_cc(replay, engine, arena_events, friendly):
    """During a real kill window, the target's teammate(s) were left totally
    uncontrolled - a coordinated cross-CC would have prevented a peel/heal."""
    out = []
    for e in arena_events:
        if e["type"] != "KILL_WINDOW" or e["team"] != "enemy":
            continue
        if e["lowestHp"] > 30:
            continue
        snap = _snapshot_at(engine, e["t"])
        if not snap:
            continue
        others = [p.name for p in replay.players.values()
                  if p.team == "enemy" and p.name != e["target"]]
        if not others:
            continue
        any_cc = any(snap["players"].get(name, {}).get("cc") for name in others)
        if any_cc:
            continue
        out.append(Mistake(
            category="Offensive",
            title="Missed Cross CC",
            t=e["t"], severity="medium", confidence=0.4,
            player=None,
            reason=(f"{e['target']} was pressured to {e['lowestHp']}% but their "
                    f"support ({', '.join(others)}) was left completely free to "
                    "peel or heal through it."),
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


def rule_missed_interrupt(replay, engine, arena_events, friendly):
    """An important enemy cast completed while a friendly interrupt was ready.

    Excludes Warlock: Spell Lock is cast by the Felhunter pet, not the player,
    so friendly-attributed INTERRUPT events never show it - tracking would
    just produce false positives. Aggregated per (available) player so
    repeats become one finding instead of one per cast.
    """
    from . import classes as classes_mod, spells

    interrupters: dict[str, tuple[str, float]] = {}   # player -> (spell, cd)
    for p in replay.friendly_players():
        if (p.cls or "").upper() == "WARLOCK":
            continue
        spell = next((s for s in classes_mod.cooldown_kit(p.cls, p.spec)
                      if spells.is_interrupt(s)), None)
        if spell:
            info = spells.cooldown_info(spell)
            interrupters[p.name] = (spell, info["cd"] if info and info["cd"] else 20.0)
    if not interrupters:
        return []

    ready_at = {name: 0.0 for name in interrupters}
    for e in arena_events:
        if e["type"] == "INTERRUPT" and e.get("source") in interrupters:
            _, cd = interrupters[e["source"]]
            ready_at[e["source"]] = e["t"] + cd

    enemy = {p.name for p in replay.players.values() if p.team == "enemy"}
    misses: dict[str, list[dict]] = {}
    for ev in replay.events:
        if ev.subevent != "SPELL_CAST_SUCCESS":
            continue
        caster = ev.src_name.split("-")[0]
        if caster not in enemy:
            continue
        rec = spells.spell(ev.spell_name)
        if not rec or not rec.get("important") or not rec.get("castTime"):
            continue
        available = [n for n, ra in ready_at.items() if ra <= ev.t]
        if not available:
            continue
        misses.setdefault(available[0], []).append(
            {"t": round(ev.t, 1), "clock": _fmt(ev.t),
             "enemySpell": ev.spell_name, "caster": caster})

    out = []
    for player, items in misses.items():
        n = len(items)
        sample = ", ".join(f"{i['clock']} {i['enemySpell']}" for i in items[:4])
        out.append(Mistake(
            category="Mechanical",
            title=f"Missed Interrupt ({n}x)" if n > 1 else "Missed Interrupt",
            t=items[0]["t"], severity="medium", confidence=0.4,
            player=player,
            reason=(f"{player} had an interrupt available {n} time(s) while an "
                    f"important enemy cast finished. e.g. {sample}."),
            evidence=items))
    return out


def rule_stacked_positioning(replay, engine, arena_events, friendly):
    """An enemy AoE effect landed on 2+ friendly targets at (near) the same
    instant - detected straight from the log (same debuff, same enemy source,
    same second, hitting multiple friendlies) rather than a distance/geometry
    heuristic, so it's exact rather than approximate.

    Restricted to DEBUFFs from an enemy source: a shared party BUFF (e.g. a
    Felhunter's Paranoia aura on its own team) also lands on 2+ friendlies at
    once but is not a positioning mistake.
    """
    groups: dict[tuple, list[str]] = {}
    for ev in replay.events:
        if ev.subevent != "SPELL_AURA_APPLIED" or not ev.spell_name:
            continue
        if ev.aura_type != "DEBUFF":
            continue
        if ev.dst_guid not in replay.players:
            continue
        dst = replay.players[ev.dst_guid]
        if dst.name not in friendly:
            continue
        if replay.team_of(ev.src_guid) != "enemy":
            continue
        src = ev.src_name.split("-")[0]
        key = (src, ev.spell_name, round(ev.t, 0))
        groups.setdefault(key, []).append(dst.name)

    out = []
    for (src, spell, t0), targets in groups.items():
        uniq = sorted(set(targets))
        if len(uniq) < 2:
            continue
        out.append(Mistake(
            category="Positioning",
            title="Stacked Positioning",
            t=t0, severity="medium", confidence=0.55,
            player=None,
            reason=(f"{' and '.join(uniq)} were both hit by {src}'s {spell} at "
                    "the same moment - standing together let one AoE effect "
                    "land on the whole team."),
            evidence=[{"t": round(t0, 1), "spell": spell, "source": src,
                       "targets": uniq}]))
    return out


def rule_missed_debuff_awareness(replay, engine, arena_events, friendly):
    """A dispellable, harmful debuff sat on a friendly for a long stretch
    despite the team having dispel access - dispels are usually cheap/low
    cooldown, so persistence alone is the signal (we don't track dispel
    readiness precisely)."""
    from . import spells

    has_dispeller = any(
        ev.subevent == "SPELL_CAST_SUCCESS" and spells.is_dispel(ev.spell_name)
        and ev.src_name.split("-")[0] in friendly
        for ev in replay.events)
    if not has_dispeller:
        return []

    open_debuffs: dict[tuple, float] = {}
    hits: dict[str, list[dict]] = {}
    for ev in replay.events:
        if ev.dst_guid not in replay.players or not ev.spell_name:
            continue
        dst = replay.players[ev.dst_guid]
        if dst.name not in friendly:
            continue
        rec = spells.spell(ev.spell_name)
        if not rec or rec.get("dispelType") != "Magic" or spells.is_noise_aura(ev.spell_name):
            continue
        key = (dst.name, ev.spell_name)
        if ev.subevent == "SPELL_AURA_APPLIED":
            open_debuffs.setdefault(key, ev.t)
        elif ev.subevent == "SPELL_AURA_REMOVED":
            start = open_debuffs.pop(key, None)
            if start is not None and ev.t - start >= 8.0:
                hits.setdefault(dst.name, []).append(
                    {"t": round(start, 1), "clock": _fmt(start),
                     "spell": ev.spell_name,
                     "durationHeld": round(ev.t - start, 1)})

    out = []
    for player, items in hits.items():
        n = len(items)
        sample = ", ".join(f"{i['clock']} {i['spell']} ({i['durationHeld']:.0f}s)"
                           for i in items[:4])
        out.append(Mistake(
            category="Defensive",
            title=f"Missed Debuff Awareness ({n}x)" if n > 1
                  else "Missed Debuff Awareness",
            t=items[0]["t"], severity="medium", confidence=0.35,
            player=player,
            reason=(f"A dispellable debuff sat on {player} for a long stretch "
                    f"{n} time(s) before being cleansed - the team had dispel "
                    f"access and didn't use it in time. e.g. {sample}."),
            evidence=items))
    return out


def rule_wrong_defensive_priority(replay, engine, arena_events, friendly):
    """A school-specific defensive (e.g. Cloak of Shadows, magic-only) was
    used while the damage taken right after was the OTHER school - the wrong
    defensive was chosen for the incoming pressure. Aggregated per player."""
    from . import spells

    hits: dict[str, list[dict]] = {}
    for e in arena_events:
        if e["type"] != "COOLDOWN_USED" or e.get("category") != "defensive":
            continue
        player = e.get("player")
        if player not in friendly:
            continue
        scope = spells.immunity_scope(e["spell"])
        if scope not in ("magic", "physical"):
            continue  # only school-specific defensives can be "wrong"
        p = replay.player_by_name(player)
        if not p:
            continue
        window_end = e["t"] + 3.0
        schools = []
        for ev in replay.events:
            if ev.t < e["t"] or ev.t > window_end:
                continue
            if ev.dst_guid != p.guid or ev.subevent not in (
                    "SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE", "RANGE_DAMAGE",
                    "SWING_DAMAGE"):
                continue
            is_physical = ev.subevent == "SWING_DAMAGE" or ev.spell_school == 1
            schools.append("physical" if is_physical else "magic")
        if not schools:
            continue
        wrong = "physical" if scope == "magic" else "magic"
        if all(s == wrong for s in schools):
            hits.setdefault(player, []).append(
                {"t": e["t"], "clock": e["clock"], "spell": e["spell"],
                 "scope": scope, "wrong": wrong})

    out = []
    for player, items in hits.items():
        n = len(items)
        sample = ", ".join(f"{i['clock']} {i['spell']}" for i in items[:4])
        out.append(Mistake(
            category="Defensive",
            title=f"Wrong Defensive Priority ({n}x)" if n > 1
                  else "Wrong Defensive Priority",
            t=items[0]["t"], severity="medium", confidence=0.4,
            player=player,
            reason=(f"{player} used a school-specific defensive against the "
                    f"wrong damage type {n} time(s). e.g. {sample}."),
            evidence=items))
    return out


def rule_energy_capping(replay, engine, arena_events, friendly):
    """Rogue energy sitting at (near) full for a sustained stretch - wasted
    regen instead of spent on pressure. Aggregated per player across the
    whole match rather than one finding per stretch."""
    out = []
    for p in replay.friendly_players():
        if (p.cls or "").upper() != "ROGUE":
            continue
        intervals: list[tuple[float, float]] = []
        capped_start = None
        last_t = None
        for snap in engine.snapshots:
            ps = snap["players"].get(p.name)
            active = bool(ps and ps.get("alive") and ps.get("powerType") == "energy"
                         and (ps.get("manaPct") or 0) >= 95)
            if active:
                if capped_start is None:
                    capped_start = snap["t"]
                last_t = snap["t"]
            elif capped_start is not None:
                if last_t - capped_start >= 4.0:
                    intervals.append((capped_start, last_t))
                capped_start = None
        if capped_start is not None and last_t - capped_start >= 4.0:
            intervals.append((capped_start, last_t))
        if not intervals:
            continue
        total = sum(b - a for a, b in intervals)
        out.append(Mistake(
            category="Resource",
            title=f"Energy Capping ({len(intervals)}x)" if len(intervals) > 1
                  else "Energy Capping",
            t=intervals[0][0], severity="low", confidence=0.4,
            player=p.name,
            reason=(f"{p.name} sat near full energy for {total:.0f}s total "
                    f"across {len(intervals)} stretch(es) - regen was wasted "
                    "instead of spent on pressure."),
            evidence=[{"start": round(a, 1), "end": round(b, 1)}
                      for a, b in intervals]))
    return out


def rule_low_mana_casting(replay, engine, arena_events, friendly):
    """A caster spent a large share of the match critically low on mana
    (<10%, out of a drink) - a chronic resource shortfall, not a one-off dip
    near a kill. Aggregated to one finding per player (percent of time spent
    critical), not one per cast, to avoid flooding the report.

    Warlocks are excluded: sustained near-empty mana between Life Taps is the
    class's normal TBC arena rotation (mana-through-health), not a mistake -
    counting Life Tap itself as "casting into low mana" would be flagging the
    fix as the problem.
    """
    out = []
    interval = engine.interval or 1.0
    snaps = engine.snapshots
    n_snaps = len(snaps)
    for p in replay.friendly_players():
        if (p.cls or "").upper() == "WARLOCK":
            continue
        low_secs = alive_secs = 0.0
        for i, snap in enumerate(snaps):
            ps = snap["players"].get(p.name)
            if not ps or not ps.get("alive") or ps.get("powerType") != "mana":
                continue
            width = (snaps[i + 1]["t"] - snap["t"]) if i + 1 < n_snaps else interval
            alive_secs += width
            if not ps.get("drinking") and (ps.get("manaPct") or 100) < 10:
                low_secs += width
        if alive_secs < 30 or low_secs / alive_secs < 0.2:
            continue
        pct = round(100.0 * low_secs / alive_secs)
        out.append(Mistake(
            category="Resource",
            title="Critically Low Mana For Extended Stretches",
            t=0.0, severity="low", confidence=0.35,
            player=p.name,
            reason=(f"{p.name} spent {pct}% of their time alive below 10% mana - "
                    "a chronic resource shortfall rather than a one-off dip near "
                    "a kill. Pool mana earlier or drink more aggressively between "
                    "engagements."),
            evidence=[{"lowManaPct": pct, "aliveSeconds": round(alive_secs)}]))
    return out


def _combat_buckets(replay: Replay) -> set[tuple[str, int]]:
    """(player_guid, second) pairs where the player dealt or received damage -
    an "in combat" proxy for out-of-combat-only mistakes (drinking,
    restealthing) that mechanically can't happen while still fighting."""
    buckets: set[tuple[str, int]] = set()
    for ev in replay.events:
        if ev.subevent not in _DAMAGE_TYPES:
            continue
        for guid in (ev.src_guid, ev.dst_guid):
            if guid.startswith("Player-"):
                buckets.add((guid, int(ev.t)))
    return buckets


def rule_missed_drink_opportunity(replay, engine, arena_events, friendly):
    """Sustained low mana in a genuinely safe window (no damage dealt or taken
    for several seconds) with no drink ever started - a free mana refill left
    on the table. You can't drink in combat, so only real lulls count."""
    combat_buckets = _combat_buckets(replay)

    def finding(player: str, start: float, end: float) -> Mistake:
        return Mistake(
            category="Resource",
            title="Missed Drink Opportunity",
            t=start, severity="low", confidence=0.35,
            player=player,
            reason=(f"{player} sat under 30% mana for {end - start:.0f}s out of "
                    "combat without drinking - a safe window to refill was "
                    "available and unused."),
            evidence=[{"start": round(start, 1), "end": round(end, 1)}])

    out = []
    for p in replay.friendly_players():
        stretch_start = None
        last_t = None
        drank = False
        for snap in engine.snapshots:
            t = snap["t"]
            ps = snap["players"].get(p.name)
            in_combat = any((p.guid, b) in combat_buckets
                            for b in range(int(t) - 4, int(t) + 1))
            eligible = bool(ps and ps.get("alive") and ps.get("powerType") == "mana"
                            and (ps.get("manaPct") or 100) < 30 and not in_combat)
            if ps and ps.get("drinking"):
                drank = True
            if eligible:
                if stretch_start is None:
                    stretch_start = t
                last_t = t
            elif stretch_start is not None:
                if last_t - stretch_start >= 6.0 and not drank:
                    out.append(finding(p.name, stretch_start, last_t))
                stretch_start, drank = None, False
        if stretch_start is not None and last_t - stretch_start >= 6.0 and not drank:
            out.append(finding(p.name, stretch_start, last_t))
    return out


def rule_off_target_during_kill_window(replay, engine, arena_events, friendly):
    """A real kill window was open on an enemy (low HP, danger territory) but
    the team's damage was mostly landing on a different enemy - a focus-fire/
    target-swap mistake rather than a DPS problem."""
    out = []
    for e in arena_events:
        if e["type"] != "KILL_WINDOW" or e["team"] != "enemy":
            continue
        if e["lowestHp"] > 35:
            continue
        window_dmg: dict[str, int] = {}
        for ev in replay.events:
            if ev.t < e["t"] or ev.t > e["end"]:
                continue
            if ev.subevent not in _DAMAGE_TYPES or not ev.amount:
                continue
            if not ev.src_name or ev.src_name.split("-")[0] not in friendly:
                continue
            tgt = replay.players.get(ev.dst_guid)
            if not tgt or tgt.team != "enemy":
                continue
            window_dmg[tgt.name] = window_dmg.get(tgt.name, 0) + ev.amount
        total = sum(window_dmg.values())
        if total <= 0:
            continue
        on_target = window_dmg.get(e["target"], 0)
        if on_target / total >= 0.5:
            continue
        top_other = max((k for k in window_dmg if k != e["target"]),
                        key=lambda k: window_dmg[k], default=None)
        out.append(Mistake(
            category="Offensive",
            title="Split Damage During Kill Window",
            t=e["t"], severity="medium", confidence=0.35,
            player=None,
            reason=(f"{e['target']} was at {e['lowestHp']}% (a real kill window) "
                    f"but only {on_target / total:.0%} of friendly damage in that "
                    f"window landed on them" +
                    (f" - most went to {top_other} instead" if top_other else "") +
                    ". Swap onto the lowest, most-pressured target to close kills."),
            evidence=[e, {"damageByTarget": window_dmg}]))
    return out


def rule_no_defensive_response(replay, engine, arena_events, friendly):
    """A real enemy threat (a major offensive or CC cooldown aimed at a
    friendly player) went by with no defensive/trinket answer within a few
    seconds - the enemy's cooldown traded for nothing. Complements
    rule_missed_kill_window (which only fires once HP is already critical):
    this catches the cooldown-level exchange itself, whether or not the
    target ever dropped low."""
    responses: dict[str, list[float]] = {}
    for e in arena_events:
        if e["type"] == "TRINKET_USED" and e.get("player") in friendly:
            responses.setdefault(e["player"], []).append(e["t"])
        elif (e["type"] == "COOLDOWN_USED" and e.get("category") == "defensive"
              and e.get("player") in friendly):
            responses.setdefault(e["player"], []).append(e["t"])

    hits: dict[str, list[dict]] = {}
    for e in arena_events:
        if e["type"] != "COOLDOWN_USED" or not e.get("major"):
            continue
        if e.get("team") != "enemy" or e.get("category") not in ("offensive", "cc"):
            continue
        target = e.get("target")
        if target not in friendly:
            continue
        if any(e["t"] <= t <= e["t"] + 4.0 for t in responses.get(target, [])):
            continue
        hits.setdefault(target, []).append(
            {"t": e["t"], "clock": e["clock"], "enemySpell": e["spell"],
             "enemyPlayer": e["player"]})

    out = []
    for player, items in hits.items():
        n = len(items)
        sample = ", ".join(f"{i['clock']} {i['enemySpell']} ({i['enemyPlayer']})"
                           for i in items[:4])
        out.append(Mistake(
            category="Defensive",
            title=f"No Defensive Response ({n}x)" if n > 1 else "No Defensive Response",
            t=items[0]["t"], severity="medium", confidence=0.35,
            player=player,
            reason=(f"{player} took a major enemy cooldown to the face {n} "
                    f"time(s) with no defensive or trinket answer within 4s. "
                    f"e.g. {sample}."),
            evidence=items))
    return out


def rule_unanswered_danger_window(replay, engine, arena_events, friendly):
    """A friendly player dropped into real danger (kill-window territory) with
    no defensive or trinket used during the window. Fires whether or not they
    survived - going unanswered is the same shape of mistake either way, but
    a death in/just after the window is already covered by the death-gated
    defensive rules, so this only reports the "got away with it" cases."""
    deaths = [e for e in arena_events if e["type"] == "DEATH"]
    out = []
    for e in arena_events:
        if e["type"] != "KILL_WINDOW" or e["team"] != "friendly":
            continue
        if e["lowestHp"] > 25:
            continue
        player = e["target"]
        if any(d["player"] == player and e["t"] <= d["t"] <= e["end"] + 5.0
               for d in deaths):
            continue  # covered by the death-gated defensive-cooldown rules
        answered = any(
            ((c["type"] == "TRINKET_USED")
             or (c["type"] == "COOLDOWN_USED" and c.get("category") == "defensive"))
            and c.get("player") == player
            and e["t"] - 1.0 <= c["t"] <= e["end"] + 1.0
            for c in arena_events)
        if answered:
            continue
        out.append(Mistake(
            category="Defensive",
            title="Unanswered Danger Window",
            t=e["t"], severity="high" if e["lowestHp"] <= 15 else "medium",
            confidence=0.4,
            player=player,
            reason=(f"{player} dropped to {e['lowestHp']}% HP with no defensive "
                    "or trinket used during the danger window" +
                    (" and their healer was CC'd" if e["healerCCdAtStart"] else "") +
                    " - they got away with it this time."),
            evidence=[e]))
    return out


def rule_missed_restealth_opportunity(replay, engine, arena_events, friendly):
    """A Rogue stayed revealed for a long, genuinely safe stretch (no damage
    dealt or taken) without restealthing. TBC Stealth can't be cast in
    combat, so only real lulls count - missing the reset costs the opener/
    Vanish-reset advantage on the next engagement."""
    combat_buckets = _combat_buckets(replay)

    def finding(player: str, start: float, end: float) -> Mistake:
        return Mistake(
            category="Mechanical",
            title="Missed Restealth Opportunity",
            t=start, severity="low", confidence=0.3,
            player=player,
            reason=(f"{player} stayed revealed for {end - start:.0f}s out of "
                    "combat without restealthing - a safe window to reset for "
                    "an opener or Vanish was available and unused."),
            evidence=[{"start": round(start, 1), "end": round(end, 1)}])

    out = []
    for p in replay.friendly_players():
        if (p.cls or "").upper() != "ROGUE":
            continue
        stretch_start = None
        last_t = None
        for snap in engine.snapshots:
            t = snap["t"]
            ps = snap["players"].get(p.name)
            in_combat = any((p.guid, b) in combat_buckets
                            for b in range(int(t) - 4, int(t) + 1))
            eligible = bool(ps and ps.get("alive") and not ps.get("stealthed")
                            and not in_combat)
            if eligible:
                if stretch_start is None:
                    stretch_start = t
                last_t = t
            elif stretch_start is not None:
                if last_t - stretch_start >= 8.0:
                    out.append(finding(p.name, stretch_start, last_t))
                stretch_start = None
        if stretch_start is not None and last_t - stretch_start >= 8.0:
            out.append(finding(p.name, stretch_start, last_t))
    return out


def rule_stationary_during_enemy_burst(replay, engine, arena_events, friendly):
    """A friendly player barely moved while the enemy had a raid-wide burst
    cooldown active (Bloodlust/Heroism and similar - spells.is_burst) and
    wasn't rooted themselves. Standing still through the enemy's biggest
    damage window gives up one of the few tools available against a cooldown
    that can't be interrupted or dispelled: repositioning to break line of
    sight or peel. Low confidence and hedged - holding a chokepoint/pillar
    can be the *correct* play, so this only fires on near-total immobility
    over a real burst window, and skips whichever friendly player did the
    most effective healing (healers legitimately hold position far more
    often than DPS)."""
    from . import spells

    open_burst: dict[str, float] = {}
    windows: list[tuple[float, float]] = []
    for e in replay.events:
        if e.dst_guid not in replay.players or not e.spell_name:
            continue
        if replay.players[e.dst_guid].team != "enemy" or not spells.is_burst(e.spell_name):
            continue
        if e.subevent == "SPELL_AURA_APPLIED":
            open_burst.setdefault(e.dst_guid, e.t)
        elif e.subevent == "SPELL_AURA_REMOVED":
            start = open_burst.pop(e.dst_guid, None)
            if start is not None:
                windows.append((start, e.t))
    for start in open_burst.values():
        windows.append((start, replay.duration))
    if not windows:
        return []

    windows.sort()
    merged: list[list[float]] = []
    for s, e in windows:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    merged = [(s, e) for s, e in merged if e - s >= 6.0]
    if not merged:
        return []

    heal_eff: dict[str, int] = {}
    for ev in replay.events:
        if ev.subevent in ("SPELL_HEAL", "SPELL_PERIODIC_HEAL") and ev.amount \
                and ev.src_guid in replay.players \
                and replay.players[ev.src_guid].team == "friendly":
            name = replay.players[ev.src_guid].name
            eff = max(ev.amount - (ev.extra.get("overhealing") or 0), 0)
            heal_eff[name] = heal_eff.get(name, 0) + eff
    healer = max(heal_eff, key=heal_eff.get) if heal_eff else None

    out = []
    for p in replay.friendly_players():
        if p.name == healer:
            continue
        for start, end in merged:
            path = []
            rooted = False
            for snap in engine.snapshots:
                t = snap["t"]
                if t < start or t > end:
                    continue
                ps = snap["players"].get(p.name)
                if not ps or not ps.get("alive"):
                    rooted = True
                    break
                if any(spells.cc_info(d) and spells.cc_info(d)["kind"] == "root"
                      for d in ps.get("debuffs", [])):
                    rooted = True
                    break
                pos = ps.get("pos")
                if pos:
                    path.append(pos)
            if rooted or len(path) < 2:
                continue
            total = sum(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
                       for (x0, y0), (x1, y1) in zip(path, path[1:]))
            if total >= 6.0:
                continue
            out.append(Mistake(
                category="Positioning",
                title="Stationary During Enemy Burst",
                t=start, severity="low", confidence=0.25,
                player=p.name,
                reason=(f"{p.name} moved only ~{total:.0f} yards over "
                        f"{end - start:.0f}s while the enemy had a burst "
                        "cooldown (Bloodlust/Heroism-type) active - may "
                        "indicate a missed chance to reposition or break "
                        "line of sight against the damage window."),
                evidence=[{"start": round(start, 1), "end": round(end, 1),
                           "totalMovement": round(total, 1)}]))
    return out


def rule_frequently_los_blocked(replay, engine, arena_events, friendly):
    """A friendly caster had casts fail to line of sight repeatedly - a real,
    log-native positioning signal (unlike proactive pillar-usage, which the
    log can't tell us about). The log never records who the blocked target
    was, so this reports the pattern (player/spell/count), not a specific
    victim. Aggregated per player; only flagged once it's a real pattern, not
    a couple of incidental blocks from normal repositioning."""
    hits: dict[str, list[dict]] = {}
    for e in arena_events:
        if e["type"] != "LOS_BLOCKED" or e.get("player") not in friendly:
            continue
        hits.setdefault(e["player"], []).append(
            {"t": e["t"], "clock": _fmt(e["t"]), "spell": e["spell"]})

    out = []
    for player, items in hits.items():
        n = len(items)
        if n < 8:
            continue
        by_spell: dict[str, int] = {}
        for i in items:
            by_spell[i["spell"]] = by_spell.get(i["spell"], 0) + 1
        top_spell = max(by_spell, key=by_spell.get)
        out.append(Mistake(
            category="Positioning",
            title=f"Frequently Line-of-Sighted ({n}x)",
            t=items[0]["t"], severity="low", confidence=0.3,
            player=player,
            reason=(f"{player} had casts fail to line of sight {n} time(s) "
                    f"(mostly {top_spell}) - close the angle before casting, "
                    "or the enemy is holding a line well against this player."),
            evidence=items[:10]))
    return out


def rule_missed_tremor_totem(replay, engine, arena_events, friendly):
    """A friendly player took a true Fear-mechanic CC (not Death Coil - a
    separate "Horrify" effect Tremor doesn't cleanse) while the friendly
    Shaman was alive and uncontrolled but had no Tremor Totem up at all - a
    totem that could have been dropped in advance. Aggregated per shaman."""
    hits: dict[str, list[dict]] = {}
    for e in arena_events:
        if e["type"] != "TREMOR_MISSED" or e["team"] != "friendly":
            continue
        hits.setdefault(e["shaman"], []).append(
            {"t": e["t"], "clock": _fmt(e["t"]), "spell": e["spell"],
             "target": e["target"]})

    out = []
    for shaman, items in hits.items():
        n = len(items)
        if n < 2:
            continue  # one fear slipping through isn't a pattern
        sample = ", ".join(f"{i['clock']} {i['spell']}->{i['target']}"
                           for i in items[:4])
        out.append(Mistake(
            category="Defensive",
            title=f"No Tremor Totem Up For Fear ({n}x)",
            t=items[0]["t"], severity="low", confidence=0.3,
            player=shaman,
            reason=(f"{shaman} was free to act {n} time(s) while a teammate "
                    "got feared, with no Tremor Totem up to cleanse it. "
                    f"e.g. {sample}."),
            evidence=items))
    return out


def detect_mistakes(replay: Replay, engine: StateEngine,
                    arena_events: list[dict]) -> list[dict]:
    friendly = _friendly_names(replay)
    mistakes: list[Mistake] = []
    mistakes += rule_cc_into_immunity(replay, engine, arena_events, friendly)
    mistakes += rule_cc_into_dr(replay, engine, arena_events, friendly)
    mistakes += rule_broke_own_cc(replay, engine, friendly)
    mistakes += rule_wasted_trinket(replay, engine, arena_events, friendly)
    mistakes += rule_late_trinket(replay, engine, arena_events, friendly)
    mistakes += rule_missed_trinket(replay, engine, arena_events, friendly)
    mistakes += rule_defensive_cooldown_overlap(replay, engine, arena_events, friendly)
    mistakes += rule_wasted_defensive_cooldown(replay, engine, arena_events, friendly)
    mistakes += rule_late_defensive_cooldown(replay, engine, arena_events, friendly)
    mistakes += rule_unused_defensive_cooldown(replay, engine, arena_events, friendly)
    mistakes += rule_missed_kill_window(replay, engine, arena_events, friendly)
    mistakes += rule_offensive_into_defensives(replay, engine, arena_events, friendly)
    mistakes += rule_missed_offensive_cooldown(replay, engine, arena_events, friendly)
    mistakes += rule_missed_cross_cc(replay, engine, arena_events, friendly)
    mistakes += rule_missed_interrupt(replay, engine, arena_events, friendly)
    mistakes += rule_stacked_positioning(replay, engine, arena_events, friendly)
    mistakes += rule_missed_debuff_awareness(replay, engine, arena_events, friendly)
    mistakes += rule_wrong_defensive_priority(replay, engine, arena_events, friendly)
    mistakes += rule_energy_capping(replay, engine, arena_events, friendly)
    mistakes += rule_mana_war(replay, engine, arena_events)
    mistakes += rule_low_mana_casting(replay, engine, arena_events, friendly)
    mistakes += rule_missed_drink_opportunity(replay, engine, arena_events, friendly)
    mistakes += rule_off_target_during_kill_window(replay, engine, arena_events, friendly)
    mistakes += rule_no_defensive_response(replay, engine, arena_events, friendly)
    mistakes += rule_unanswered_danger_window(replay, engine, arena_events, friendly)
    mistakes += rule_missed_tremor_totem(replay, engine, arena_events, friendly)
    mistakes += rule_missed_restealth_opportunity(replay, engine, arena_events, friendly)
    mistakes += rule_stationary_during_enemy_burst(replay, engine, arena_events, friendly)
    mistakes += rule_frequently_los_blocked(replay, engine, arena_events, friendly)
    mistakes.sort(key=lambda m: (-SEV[m.severity], -m.confidence, m.t))
    return [m.to_dict() for m in mistakes]
