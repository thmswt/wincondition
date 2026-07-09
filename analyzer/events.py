"""Stage 3 - Arena Event Engine.

Raw combat-log events are too low level. This stage folds them into
*meaningful* arena events: CC chains, CC-into-DR, dispels/purges, interrupts,
trinket usage, kill windows, drink/mana events and deaths.

Each detected event is a plain dict with at least ``type`` and ``t`` so it
serialises straight into the ARF replay and is easy to feed the LLM.
"""

from __future__ import annotations

from .replay import Replay
from .state import StateEngine
from . import spells


def _fmt(t: float) -> str:
    m, s = divmod(int(t), 60)
    return f"{m}:{s:02d}"


def _cc_applications(replay: Replay) -> list[dict]:
    out = []
    for e in replay.events:
        if e.subevent != "SPELL_AURA_APPLIED" or e.aura_type != "DEBUFF":
            continue
        info = spells.cc_info(e.spell_name)
        if not info or not e.dst_guid.startswith("Player-"):
            continue
        out.append({"t": e.t, "spell": e.spell_name, "kind": info["kind"],
                    "dr": info["dr"], "target": e.dst_name.split("-")[0],
                    "target_guid": e.dst_guid,
                    "source": e.src_name.split("-")[0]})
    return out


def detect_cc_chains(replay: Replay, max_gap: float = 1.5) -> list[dict]:
    """Group CC on the same target with small gaps into a single chain event."""
    apps = _cc_applications(replay)
    by_target: dict[str, list[dict]] = {}
    for a in apps:
        by_target.setdefault(a["target_guid"], []).append(a)

    chains = []
    for guid, items in by_target.items():
        items.sort(key=lambda a: a["t"])
        cur: list[dict] = []
        for a in items:
            if cur and a["t"] - cur[-1]["t"] > max_gap:
                if len(cur) >= 2:
                    chains.append(_chain_event(cur))
                cur = []
            cur.append(a)
        if len(cur) >= 2:
            chains.append(_chain_event(cur))
    chains.sort(key=lambda c: c["t"])
    return chains


def _chain_event(items: list[dict]) -> dict:
    return {
        "type": "CC_CHAIN",
        "t": round(items[0]["t"], 1),
        "target": items[0]["target"],
        "by": sorted({i["source"] for i in items}),
        "spells": [i["spell"] for i in items],
        "duration": round(items[-1]["t"] - items[0]["t"], 1),
        "count": len(items),
    }


def detect_cc_into_dr(engine: StateEngine) -> list[dict]:
    """CC applied while the target's DR for that category is already reduced."""
    out = []
    for d in engine.dr_applications:
        if d.level >= 1:
            out.append({
                "type": "CC_INTO_DR",
                "t": round(d.t, 1),
                "target": d.target, "source": d.source, "spell": d.spell,
                "category": d.category, "drLevel": d.level_name,
            })
    return out


def detect_cc_into_immunity(replay: Replay) -> list[dict]:
    """CC landed on a target that is currently immune to it = fully wasted CC.

    e.g. Fear/Bash into Cyclone or Banish, or a stun into an Ice-Blocked mage.
    Detected two ways: (a) a single-target CC cast (`SPELL_CAST_SUCCESS`) while
    the target holds a blocking immunity aura, or (b) a CC that the log itself
    reports as `SPELL_MISSED` with missType `IMMUNE`. School is respected:
    Cloak of Shadows only blocks magic CC, Blessing of Protection only physical.
    """
    active: dict[str, dict] = {}     # target guid -> {aura: scope}
    out = []
    seen = set()

    def emit(ev, scope_aura):
        key = (ev.src_guid, ev.dst_guid, ev.spell_name, round(ev.t, 0))
        if key in seen:
            return
        seen.add(key)
        out.append({
            "type": "CC_INTO_IMMUNITY", "t": round(ev.t, 1),
            "source": ev.src_name.split("-")[0],
            "target": ev.dst_name.split("-")[0],
            "team": replay.team_of(ev.src_guid) or "?",
            "spell": ev.spell_name, "immunity": scope_aura})

    for ev in replay.events:
        # maintain target immunity state (immunities can be buffs or debuffs)
        scope = spells.immunity_scope(ev.spell_name)
        if scope and ev.dst_guid.startswith("Player-"):
            if ev.subevent in ("SPELL_AURA_APPLIED", "SPELL_AURA_REFRESH"):
                active.setdefault(ev.dst_guid, {})[ev.spell_name] = scope
            elif ev.subevent == "SPELL_AURA_REMOVED":
                active.get(ev.dst_guid, {}).pop(ev.spell_name, None)
        if ev.subevent == "UNIT_DIED" and ev.dst_guid in active:
            active[ev.dst_guid].clear()

        info = spells.cc_info(ev.spell_name)
        if not info or not ev.dst_guid.startswith("Player-"):
            continue
        is_magic = spells.cc_is_magic(ev.spell_name)

        # (b) the log told us directly it was immune; name the aura if we know it
        if ev.subevent.endswith("_MISSED") and ev.extra.get("miss_type") == "IMMUNE":
            blocking = next((a for a, sc in active.get(ev.dst_guid, {}).items()
                             if spells.immunity_blocks(sc, is_magic)), "an immunity")
            emit(ev, blocking)
            continue

        # (a) single-target CC cast into a tracked blocking immunity
        if ev.subevent == "SPELL_CAST_SUCCESS":
            for aura, sc in active.get(ev.dst_guid, {}).items():
                if spells.immunity_blocks(sc, is_magic):
                    emit(ev, aura)
                    break
    return out


def detect_trinkets(replay: Replay) -> list[dict]:
    out = []
    seen = set()
    for e in replay.events:
        if e.subevent not in ("SPELL_CAST_SUCCESS", "SPELL_AURA_APPLIED"):
            continue
        if not spells.is_trinket(e.spell_name, e.spell_id):
            continue
        if not e.src_guid.startswith("Player-"):
            continue
        key = (e.src_guid, round(e.t, 0))
        if key in seen:
            continue
        seen.add(key)
        p = replay.players.get(e.src_guid)
        out.append({"type": "TRINKET_USED", "t": round(e.t, 1),
                    "player": p.name if p else e.src_name.split("-")[0],
                    "team": p.team if p else "?", "spell": e.spell_name})
    return out


def detect_dispels(replay: Replay) -> list[dict]:
    out = []
    for e in replay.events:
        if e.subevent not in ("SPELL_DISPEL", "SPELL_STOLEN") and not (
                e.subevent == "SPELL_CAST_SUCCESS" and spells.is_dispel(e.spell_name)
                and e.dst_guid and e.dst_guid != e.src_guid):
            continue
        if e.subevent in ("SPELL_DISPEL", "SPELL_STOLEN"):
            removed = e.extra.get("extra_spell_name")
        else:
            removed = None
        out.append({"type": "DISPEL", "t": round(e.t, 1),
                    "source": e.src_name.split("-")[0],
                    "target": e.dst_name.split("-")[0] if e.dst_name else None,
                    "spell": e.spell_name, "removed": removed,
                    "removedCooldown": spells.is_cooldown_buff(removed)})
    return out


def detect_cooldowns(engine: StateEngine) -> list[dict]:
    """Every major-or-minor cooldown use; ``major`` flags the timeline-worthy."""
    out = []
    for cu in engine.cooldowns_used:
        out.append({"type": "COOLDOWN_USED", "t": round(cu.t, 1),
                    "player": cu.player, "team": cu.team, "spell": cu.spell,
                    "spellId": cu.spell_id, "target": cu.target,
                    "category": cu.category, "readyAt": round(cu.ready_at, 1),
                    "major": spells.is_major_cooldown(cu.spell)})
    return out


def detect_interrupts(replay: Replay) -> list[dict]:
    out = []
    for e in replay.events:
        if e.subevent != "SPELL_INTERRUPT":
            continue
        out.append({"type": "INTERRUPT", "t": round(e.t, 1),
                    "source": e.src_name.split("-")[0],
                    "target": e.dst_name.split("-")[0],
                    "spell": e.spell_name,
                    "interrupted": e.extra.get("extra_spell_name")})
    return out


def detect_deaths(engine: StateEngine) -> list[dict]:
    return [{"type": "DEATH", "t": round(d.t, 1), "player": d.player,
             "team": d.team} for d in engine.deaths]


def detect_kill_windows(replay: Replay, engine: StateEngine,
                        hp_threshold: float = 30.0,
                        min_len: float = 1.0) -> list[dict]:
    """Spans where a player sits below ``hp_threshold`` while alive.

    Annotated with whether that player's healer was CC'd at the window start -
    the classic "should have died here" condition.
    """
    healers = {p.team: p for p in replay.players.values()
               if p.cls in ("DRUID", "PRIEST", "PALADIN", "SHAMAN")}
    windows = []
    open_win: dict[str, dict] = {}
    for snap in engine.snapshots:
        t = snap["t"]
        for name, ps in snap["players"].items():
            low = ps["alive"] and ps["hp"] <= hp_threshold and ps["hp"] > 0
            if low and name not in open_win:
                team = _team_of_name(replay, name)
                healer = healers.get(team)
                healer_cc = False
                if healer and healer.name in snap["players"]:
                    healer_cc = bool(snap["players"][healer.name].get("cc"))
                open_win[name] = {"start": t, "minhp": ps["hp"],
                                  "healer_cc_at_start": healer_cc,
                                  "team": team}
            elif low and name in open_win:
                open_win[name]["minhp"] = min(open_win[name]["minhp"], ps["hp"])
            elif not low and name in open_win:
                w = open_win.pop(name)
                if t - w["start"] >= min_len:
                    windows.append(_kill_window(name, w, t))
    for name, w in open_win.items():
        windows.append(_kill_window(name, w, engine.snapshots[-1]["t"]))
    windows.sort(key=lambda w: w["t"])
    return windows


def _kill_window(name: str, w: dict, end: float) -> dict:
    return {"type": "KILL_WINDOW", "t": round(w["start"], 1),
            "target": name, "team": w["team"], "end": round(end, 1),
            "lowestHp": round(w["minhp"]),
            "healerCCdAtStart": w["healer_cc_at_start"]}


def detect_mana_events(replay: Replay, engine: StateEngine) -> list[dict]:
    """Drink start/stop and out-of-mana moments (decisive in a drain mirror)."""
    out = []
    oom_seen = set()
    drinking = set()
    for snap in engine.snapshots:
        for name, ps in snap["players"].items():
            mana = ps.get("manaPct")
            if mana is not None and mana <= 5 and name not in oom_seen and ps["alive"]:
                oom_seen.add(name)
                out.append({"type": "OUT_OF_MANA", "t": snap["t"], "player": name,
                            "team": _team_of_name(replay, name)})
            is_drink = ps.get("drinking", False)
            if is_drink and name not in drinking:
                drinking.add(name)
                out.append({"type": "DRINK_START", "t": snap["t"], "player": name})
            elif not is_drink and name in drinking:
                drinking.discard(name)
                out.append({"type": "DRINK_STOP", "t": snap["t"], "player": name})
    return out


def detect_totems(replay: Replay) -> list[dict]:
    """Totem drop -> replacement/owner-death/match-end lifespan, one entry
    per totem "life" (keyed by elemental slot, see spells.TOTEM_SLOTS).

    Totems never log UNIT_DIED even when killed by AoE - they just silently
    stop existing. So a totem's *observed* lifespan ends at whichever comes
    first: the same player dropping another totem in the same slot
    (replacement - whether voluntary or forced by the old one already being
    dead), the player's own death, or the match ending. That's an upper
    bound on true uptime when the totem died early to damage rather than
    being replaced, but the log gives no other signal to detect that.
    """
    open_totems: dict[tuple[str, str], dict] = {}
    out = []

    def close(key, end_t, reason):
        rec = open_totems.pop(key, None)
        if rec is None:
            return
        out.append({"type": "TOTEM", "t": round(rec["start"], 1),
                    "end": round(max(end_t, rec["start"]), 1),
                    "player": rec["player"], "team": rec["team"],
                    "totem": rec["totem"], "endReason": reason})

    for e in replay.events:
        if (e.subevent == "SPELL_SUMMON" and e.spell_name
                and e.src_guid.startswith("Player-")
                and e.dst_guid.startswith("Creature-")):
            p = replay.players.get(e.src_guid)
            if not p:
                continue
            slot = spells.totem_slot(e.spell_name) or e.spell_name
            key = (e.src_guid, slot)
            close(key, e.t, "replaced")
            open_totems[key] = {"start": e.t, "player": p.name, "team": p.team,
                                "totem": e.spell_name}
        elif e.subevent == "UNIT_DIED" and e.dst_guid in replay.players:
            for key in [k for k in open_totems if k[0] == e.dst_guid]:
                close(key, e.t, "ownerDied")

    for key in list(open_totems):
        close(key, replay.duration, "matchEnd")

    out.sort(key=lambda te: te["t"])
    return out


_TREMOR_EARLY_REMOVAL_WINDOW = 6.0  # ~= Tremor Totem's cleanse-pulse cadence


def _snap_at(engine: StateEngine, t: float) -> dict | None:
    if not engine.snapshots:
        return None
    idx = min(max(int(round(t / (engine.interval or 1.0))), 0),
             len(engine.snapshots) - 1)
    return engine.snapshots[idx]


def detect_tremor_interactions(replay: Replay, engine: StateEngine) -> list[dict]:
    """Tremor Totem cleanses true Fear-mechanic CC (``ccKind == "fear"``:
    Fear, Howl of Terror, Psychic Scream, Intimidating Shout, Scare Beast) on
    party members - NOT Death Coil, which is a mechanically separate
    "Horrify" effect in TBC that doesn't even share DR with Fear (see
    COVERAGE_GAPS.md #6 - any change here must keep filtering on
    ``kind == "fear"``, never lump Death Coil in).

    The cleanse itself is never directly logged, only inferred: a
    fear-mechanic debuff removed within a few seconds of being applied while
    the target's own team had a Tremor Totem up is credited as a cleanse
    (``TREMOR_CLEANSE``); a fear-mechanic debuff landing while that team's
    Shaman was alive, uncontrolled, and had no Tremor Totem up at all is
    flagged as a missed setup (``TREMOR_MISSED``).
    """
    totems = [t for t in detect_totems(replay) if t["totem"] == "Tremor Totem"]
    apps = [a for a in _cc_applications(replay) if a["kind"] == "fear"]
    removals = [(e.dst_guid, e.spell_name, e.t) for e in replay.events
               if e.subevent == "SPELL_AURA_REMOVED" and e.spell_name]

    def next_removal(target_guid, spell, applied_t):
        cands = [t for g, s, t in removals
                if g == target_guid and s == spell and t >= applied_t]
        return min(cands) if cands else None

    out = []
    for a in apps:
        team = replay.team_of(a["target_guid"])
        if team not in ("friendly", "enemy"):
            continue
        totem_up = next((te for te in totems if te["team"] == team
                         and te["t"] <= a["t"] <= te["end"]), None)
        removed = next_removal(a["target_guid"], a["spell"], a["t"])
        if totem_up and removed is not None \
                and removed - a["t"] <= _TREMOR_EARLY_REMOVAL_WINDOW:
            out.append({"type": "TREMOR_CLEANSE", "t": round(a["t"], 1),
                        "team": team, "target": a["target"], "spell": a["spell"],
                        "shaman": totem_up["player"],
                        "removedAfter": round(removed - a["t"], 1)})
            continue
        if totem_up:
            continue
        shaman = next((p for p in replay.players.values()
                       if p.team == team and (p.cls or "").upper() == "SHAMAN"),
                      None)
        if not shaman or (shaman.died_at is not None and shaman.died_at <= a["t"]):
            continue
        snap = _snap_at(engine, a["t"])
        ps = snap["players"].get(shaman.name) if snap else None
        if ps and ps.get("cc"):
            continue  # Shaman was CC'd themselves - not a setup failure
        out.append({"type": "TREMOR_MISSED", "t": round(a["t"], 1),
                    "team": team, "target": a["target"], "spell": a["spell"],
                    "shaman": shaman.name})
    out.sort(key=lambda e: e["t"])
    return out


def detect_los_blocks(replay: Replay) -> list[dict]:
    """A cast failed because the target was out of line of sight - a direct,
    log-native positioning signal, unlike proactive pillar-humping (which
    would need per-map geometry the log doesn't give us). ``SPELL_CAST_FAILED``
    never carries a target (dst is always the zero-GUID/"nil" in this client),
    so this can only report *who* got blocked and how often, never *against
    whom* - don't guess a target from context.
    """
    out = []
    for e in replay.events:
        if e.subevent != "SPELL_CAST_FAILED" or not e.src_guid.startswith("Player-"):
            continue
        if e.extra.get("failed_type") != "Target not in line of sight":
            continue
        p = replay.players.get(e.src_guid)
        if not p:
            continue
        out.append({"type": "LOS_BLOCKED", "t": round(e.t, 1),
                    "player": p.name, "team": p.team, "spell": e.spell_name})
    return out


def _team_of_name(replay: Replay, name: str) -> str:
    p = replay.player_by_name(name)
    return p.team if p else "?"


def detect_all(replay: Replay, engine: StateEngine) -> list[dict]:
    events = []
    events += detect_deaths(engine)
    events += detect_trinkets(replay)
    events += detect_cc_chains(replay)
    events += detect_cc_into_dr(engine)
    events += detect_cc_into_immunity(replay)
    events += detect_dispels(replay)
    events += detect_cooldowns(engine)
    events += detect_interrupts(replay)
    events += detect_kill_windows(replay, engine)
    events += detect_mana_events(replay, engine)
    events += detect_totems(replay)
    events += detect_tremor_interactions(replay, engine)
    events += detect_los_blocks(replay)
    events.sort(key=lambda e: (e["t"], e["type"]))
    for e in events:
        e["clock"] = _fmt(e["t"])
    return events
