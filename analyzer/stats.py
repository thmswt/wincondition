"""Match statistics, derived from the raw events (Stage 5 input).

Damage/healing/CC/interrupt/dispel tallies, buff/debuff uptime and cooldown
usage per player. Effective healing subtracts overhealing; uptime is active
seconds divided by match length. All numbers come straight from the log.
"""

from __future__ import annotations

from collections import defaultdict

from .replay import Replay
from .state import StateEngine
from . import spells

# Aura uptime below this percentage is dropped to keep the output readable.
_UPTIME_MIN_PCT = 5.0

_DAMAGE_EVENTS = ("SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE", "RANGE_DAMAGE",
                  "SWING_DAMAGE", "DAMAGE_SHIELD", "DAMAGE_SPLIT")
_HEAL_EVENTS = ("SPELL_HEAL", "SPELL_PERIODIC_HEAL")


def build_stats(replay: Replay, engine: StateEngine,
                arena_events: list[dict] | None = None) -> dict:
    dmg_done = defaultdict(int)
    heal_eff = defaultdict(int)
    cc_applied = defaultdict(int)
    interrupts = defaultdict(int)
    dispels = defaultdict(int)

    def owner_name(guid: str, fallback: str) -> str:
        if guid in replay.players:
            return replay.players[guid].name
        owner = replay.pet_owner.get(guid)
        if owner and owner in replay.players:
            return replay.players[owner].name + " (pet)"
        return fallback.split("-")[0] if fallback else guid

    from . import spells
    for e in replay.events:
        sub = e.subevent
        if sub in _DAMAGE_EVENTS and e.amount:
            dmg_done[owner_name(e.src_guid, e.src_name)] += e.amount
        elif sub in _HEAL_EVENTS and e.amount:
            eff = e.amount - (e.extra.get("overhealing") or 0)
            heal_eff[owner_name(e.src_guid, e.src_name)] += max(eff, 0)
        elif sub == "SPELL_AURA_APPLIED" and e.aura_type == "DEBUFF" \
                and spells.cc_info(e.spell_name):
            cc_applied[owner_name(e.src_guid, e.src_name)] += 1
        elif sub == "SPELL_INTERRUPT":
            interrupts[owner_name(e.src_guid, e.src_name)] += 1
        elif sub in ("SPELL_DISPEL", "SPELL_STOLEN"):
            dispels[owner_name(e.src_guid, e.src_name)] += 1

    def per_player(d):
        return {k: v for k, v in sorted(d.items(), key=lambda kv: -kv[1])}

    cooldown_usage, cooldown_by_category = _cooldown_usage(engine)
    buff_uptime, debuff_uptime = _aura_uptime(replay)

    return {
        "damageDone": per_player(dmg_done),
        "effectiveHealing": per_player(heal_eff),
        "ccApplied": per_player(cc_applied),
        "interrupts": per_player(interrupts),
        "dispels": per_player(dispels),
        "cooldownUsage": cooldown_usage,
        "cooldownsByCategory": cooldown_by_category,
        "buffUptime": buff_uptime,
        "debuffUptime": debuff_uptime,
        "healerPressure": _healer_pressure(replay, engine, heal_eff, arena_events or []),
        "totemUptime": _totem_uptime(arena_events or [], replay.duration or 1.0),
    }


def _cooldown_usage(engine: StateEngine):
    """Per-player {spell: count} and {category: count} from the state engine."""
    by_spell: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    by_cat: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for cu in engine.cooldowns_used:
        by_spell[cu.player][cu.spell] += 1
        by_cat[cu.player][cu.category] += 1

    def order(d):
        return {p: {k: v for k, v in sorted(s.items(), key=lambda kv: -kv[1])}
                for p, s in d.items()}

    return order(by_spell), order(by_cat)


def _healer_pressure(replay: Replay, engine: StateEngine, heal_eff: dict,
                     arena_events: list[dict]) -> dict:
    """Sustained pressure on each team's healer, keyed {"friendly"|"enemy": {...}}.

    The healer is identified by effective-healing share (highest ``heal_eff``
    on the team) rather than a class guess, since a hybrid class may not be
    played as the healer. Pressure = CC uptime, time spent under 50% HP,
    forced interrupts taken, and healing throughput while CC'd vs free-casting
    (a big drop there means CC is denying real output, not just chip damage).
    """
    out: dict[str, dict] = {}
    interval = engine.interval or 1.0
    snaps = engine.snapshots
    n_snaps = len(snaps)
    if not n_snaps:
        return out

    def snap_index(t: float) -> int:
        return min(max(int(t // interval), 0), n_snaps - 1)

    for team in ("friendly", "enemy"):
        team_players = [p for p in replay.players.values() if p.team == team]
        if not team_players:
            continue
        healer = max(team_players, key=lambda p: heal_eff.get(p.name, 0))
        if heal_eff.get(healer.name, 0) <= 0:
            continue
        name = healer.name

        cc_secs = low_hp_secs = alive_secs = 0.0
        for i, snap in enumerate(snaps):
            ps = snap["players"].get(name)
            if not ps or not ps.get("alive"):
                continue
            width = (snaps[i + 1]["t"] - snap["t"]) if i + 1 < n_snaps else interval
            alive_secs += width
            if ps.get("cc"):
                cc_secs += width
            if ps.get("hp", 100) < 50:
                low_hp_secs += width

        heal_under_cc = heal_free = 0
        for e in replay.events:
            if e.subevent not in _HEAL_EVENTS or not e.amount:
                continue
            if e.src_guid not in replay.players or replay.players[e.src_guid].name != name:
                continue
            eff = max(e.amount - (e.extra.get("overhealing") or 0), 0)
            ps = snaps[snap_index(e.t)]["players"].get(name)
            if ps and ps.get("cc"):
                heal_under_cc += eff
            else:
                heal_free += eff

        interrupts_taken = sum(1 for e in arena_events
                               if e["type"] == "INTERRUPT" and e.get("target") == name)

        out[team] = {
            "player": name,
            "ccUptimePct": round(100.0 * cc_secs / alive_secs) if alive_secs else 0,
            "timeBelow50HpPct": round(100.0 * low_hp_secs / alive_secs) if alive_secs else 0,
            "interruptsTaken": interrupts_taken,
            "healingPerSecUnderCc": round(heal_under_cc / cc_secs, 1) if cc_secs else 0.0,
            "healingPerSecFree": (round(heal_free / (alive_secs - cc_secs), 1)
                                  if (alive_secs - cc_secs) > 0 else 0.0),
        }
    return out


def _totem_uptime(arena_events: list[dict], duration: float) -> dict:
    """Percent of match time each totem (by name) was up, per Shaman.

    Built from ``events.detect_totems``' TOTEM lifespans (drop -> replacement/
    owner-death/match-end) rather than aura tracking - totems aren't players
    and never log their own death, so this is the only signal available.
    """
    totals: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for e in arena_events:
        if e["type"] != "TOTEM":
            continue
        totals[e["player"]][e["totem"]] += max(0.0, e["end"] - e["t"])

    out = {}
    for player, totems in totals.items():
        out[player] = {name: round(100.0 * secs / duration)
                       for name, secs in sorted(totems.items(), key=lambda kv: -kv[1])}
    return out


def _aura_uptime(replay: Replay):
    """Percent of match time each (non-noise) aura was active, per player.

    Returns (buffUptime, debuffUptime), each {player: {aura: pct}}. Intervals
    are built from APPLIED/REMOVED; auras still up at the player's death (or at
    match end) are closed there. REFRESH/DOSE events don't change presence.
    """
    duration = replay.duration or 1.0
    # (guid, aura) -> {"start": t, "type": BUFF/DEBUFF}
    open_auras: dict[tuple, dict] = {}
    # (guid, aura) -> [accumulated_seconds, type]
    totals: dict[tuple, list] = defaultdict(lambda: [0.0, None])

    def close(key, end_t):
        rec = open_auras.pop(key, None)
        if rec is not None:
            totals[key][0] += max(0.0, end_t - rec["start"])
            totals[key][1] = rec["type"]

    death_t = {g: p.died_at for g, p in replay.players.items()
               if p.died_at is not None}

    for e in replay.events:
        if not e.dst_guid.startswith("Player-") or not e.spell_name:
            continue
        if spells.is_noise_aura(e.spell_name):
            continue
        key = (e.dst_guid, e.spell_name)
        if e.subevent == "SPELL_AURA_APPLIED":
            if key not in open_auras:
                open_auras[key] = {"start": e.t, "type": e.aura_type or "BUFF"}
        elif e.subevent == "SPELL_AURA_REMOVED":
            close(key, e.t)
        elif e.subevent == "UNIT_DIED" and e.dst_guid in replay.players:
            # death clears all auras on the unit
            for k in [k for k in open_auras if k[0] == e.dst_guid]:
                close(k, e.t)

    for key in list(open_auras):
        end = death_t.get(key[0], duration)
        close(key, end)

    buffs: dict[str, dict] = defaultdict(dict)
    debuffs: dict[str, dict] = defaultdict(dict)
    for (guid, aura), (secs, atype) in totals.items():
        pct = 100.0 * secs / duration
        if pct < _UPTIME_MIN_PCT:
            continue
        name = replay.players[guid].name if guid in replay.players else guid
        bucket = debuffs if atype == "DEBUFF" else buffs
        bucket[name][aura] = round(pct)

    def order(d):
        return {p: {k: v for k, v in sorted(a.items(), key=lambda kv: -kv[1])}
                for p, a in d.items()}

    return order(buffs), order(debuffs)
