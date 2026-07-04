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


def build_stats(replay: Replay, engine: StateEngine) -> dict:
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
