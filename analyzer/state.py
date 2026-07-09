"""Stage 2 - Arena State Engine.

Replays every event in order and maintains the full arena state (per-player
resources, status, position, buffs, debuffs, active CC, cooldowns, DR). The
engine is deterministic: same log in, same state out.

Two kinds of output are produced:
  * 1-second snapshots (`snapshots`) for replay navigation / the timeline UI.
  * derived timelines the later stages consume without re-walking the log:
    `cooldowns_used`, `dr_applications`, `deaths`.

We never *infer* intent here - only mechanical state transitions.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from .replay import Replay
from . import spells


@dataclass
class PlayerState:
    guid: str
    name: str
    cls: Optional[str]
    team: str
    alive: bool = True
    hp: float = 100.0           # percent
    power: Optional[float] = None
    power_max: Optional[float] = None
    x: Optional[float] = None
    y: Optional[float] = None
    facing: Optional[float] = None
    drinking: bool = False
    stealthed: bool = False
    buffs: dict = field(default_factory=dict)     # name -> {t, stacks}
    debuffs: dict = field(default_factory=dict)   # name -> {t, src, stacks}

    def active_cc(self) -> list[str]:
        return [n for n in self.debuffs if spells.cc_info(n)]

    def power_type(self) -> str:
        """The unit's resource type — mana / rage / energy.

        Inferred from class and (for druids) the active shapeshift form rather
        than the logged powerType field, which is unreliable for
        SPELL_CAST_SUCCESS in this client. Bear/Dire Bear -> rage, Cat -> energy,
        every other form (and caster) -> mana.
        """
        cls = (self.cls or "").upper()
        if cls == "DRUID":
            if "Dire Bear Form" in self.buffs or "Bear Form" in self.buffs:
                return "rage"
            if "Cat Form" in self.buffs:
                return "energy"
            return "mana"
        if cls == "ROGUE":
            return "energy"
        if cls == "WARRIOR":
            return "rage"
        return "mana"

    def snapshot(self) -> dict:
        cc = self.active_cc()
        buff_names = sorted(n for n in self.buffs if not spells.is_noise_aura(n))
        debuff_names = sorted(self.debuffs.keys())
        snap = {
            "hp": round(self.hp),
            "alive": self.alive,
            "buffs": buff_names,
            "debuffs": debuff_names,
        }
        # Sparse: only auras currently stacked beyond 1 (e.g. Lifebloom x3),
        # so the common single-stack case doesn't bloat every snapshot.
        stacks = {}
        for n in buff_names:
            s = self.buffs[n].get("stacks", 1)
            if s > 1:
                stacks[n] = s
        for n in debuff_names:
            s = self.debuffs[n].get("stacks", 1)
            if s > 1:
                stacks[n] = s
        if stacks:
            snap["stacks"] = stacks
        if cc:
            snap["cc"] = cc
        if self.drinking:
            snap["drinking"] = True
        if self.stealthed:
            snap["stealthed"] = True
        if self.power is not None and self.power_max:
            snap["manaPct"] = round(100.0 * self.power / self.power_max)
            snap["powerType"] = self.power_type()
        if self.x is not None:
            snap["pos"] = [round(self.x, 1), round(self.y, 1)]
        return snap


@dataclass
class CooldownUse:
    t: float
    player: str
    team: str
    spell: str
    category: str
    ready_at: float
    spell_id: Optional[int] = None
    target: Optional[str] = None


@dataclass
class DRApplication:
    t: float
    target: str
    source: str
    spell: str
    category: str
    level: int          # 0 full, 1 half, 2 quarter, 3 immune
    level_name: str


@dataclass
class Death:
    t: float
    player: str
    team: str


class StateEngine:
    def __init__(self, replay: Replay, snapshot_interval: float = 1.0):
        self.replay = replay
        self.interval = snapshot_interval
        self.states: dict[str, PlayerState] = {
            g: PlayerState(guid=g, name=p.name, cls=p.cls, team=p.team)
            for g, p in replay.players.items()
        }
        self.snapshots: list[dict] = []
        self.cooldowns_used: list[CooldownUse] = []
        self.dr_applications: list[DRApplication] = []
        self.deaths: list[Death] = []
        # DR memory: (target_guid, category) -> {"level": int, "window_end": float}
        self._dr: dict[tuple, dict] = {}

    # -- helpers -----------------------------------------------------------
    def _ps(self, guid: str) -> Optional[PlayerState]:
        return self.states.get(guid)

    def _apply_advanced(self, guid: str, ev) -> None:
        ps = self._ps(guid)
        if not ps or not ev.advanced:
            return
        a = ev.advanced
        if a.hp is not None:
            ps.hp = a.hp
        if a.power is not None:
            ps.power = a.power
        if a.power_max is not None:
            ps.power_max = a.power_max
        if a.x is not None:
            ps.x, ps.y, ps.facing = a.x, a.y, a.facing

    def _record_dr(self, ev) -> None:
        info = spells.cc_info(ev.spell_name)
        if not info or not ev.dst_guid.startswith("Player-"):
            return
        cat = info["dr"]
        key = (ev.dst_guid, cat)
        mem = self._dr.get(key)
        if mem and ev.t <= mem["window_end"]:
            level = min(mem["level"] + 1, 3)
        else:
            level = 0
        self._dr[key] = {"level": level, "window_end": ev.t + spells.DR_RESET_SECONDS}
        tgt = self._ps(ev.dst_guid)
        src = self._ps(ev.src_guid)
        self.dr_applications.append(DRApplication(
            t=ev.t, target=tgt.name if tgt else ev.dst_name,
            source=src.name if src else ev.src_name,
            spell=ev.spell_name, category=cat, level=level,
            level_name=spells.DR_LEVELS[level]))

    def _refresh_dr_window(self, ev) -> None:
        info = spells.cc_info(ev.spell_name)
        if not info:
            return
        key = (ev.dst_guid, info["dr"])
        if key in self._dr:
            self._dr[key]["window_end"] = ev.t + spells.DR_RESET_SECONDS

    # -- main loop ---------------------------------------------------------
    def run(self) -> "StateEngine":
        next_snap = 0.0
        for ev in self.replay.events:
            # Take snapshots up to (and including) this event's time.
            while ev.t >= next_snap:
                self._take_snapshot(next_snap)
                next_snap += self.interval

            self._handle(ev)
        # final snapshot at the end
        self._take_snapshot(round(next_snap, 1))
        return self

    def _handle(self, ev) -> None:
        sub = ev.subevent

        # Unit state from advanced block (source and dest both carry info).
        if ev.advanced:
            self._apply_advanced(ev.advanced.info_guid, ev)

        if sub == "SPELL_AURA_APPLIED" or sub == "SPELL_AURA_REFRESH":
            ps = self._ps(ev.dst_guid)
            if ps and ev.spell_name:
                if ev.aura_type == "DEBUFF":
                    if sub == "SPELL_AURA_APPLIED":
                        ps.debuffs[ev.spell_name] = {"t": ev.t, "src": ev.src_name,
                                                     "stacks": 1}
                        self._record_dr(ev)
                    else:
                        self._refresh_dr_window(ev)
                else:
                    if sub == "SPELL_AURA_APPLIED":
                        ps.buffs[ev.spell_name] = {"t": ev.t, "stacks": 1}
                    elif ev.spell_name in ps.buffs:
                        ps.buffs[ev.spell_name]["t"] = ev.t
                    else:
                        ps.buffs[ev.spell_name] = {"t": ev.t, "stacks": 1}
                    if ev.spell_name.lower() == "drink":
                        ps.drinking = True
                    elif ev.spell_name.lower() == "stealth":
                        ps.stealthed = True

        # A stack count change (e.g. Lifebloom building to x3) - the initial
        # APPLIED above already seeded the record at 1 stack.
        elif sub in ("SPELL_AURA_APPLIED_DOSE", "SPELL_AURA_REMOVED_DOSE"):
            ps = self._ps(ev.dst_guid)
            if ps and ev.spell_name and ev.amount is not None:
                bucket = ps.debuffs if ev.aura_type == "DEBUFF" else ps.buffs
                rec = bucket.get(ev.spell_name)
                if rec is not None:
                    rec["stacks"] = ev.amount
                elif ev.aura_type == "DEBUFF":
                    bucket[ev.spell_name] = {"t": ev.t, "src": ev.src_name,
                                             "stacks": ev.amount}
                else:
                    bucket[ev.spell_name] = {"t": ev.t, "stacks": ev.amount}

        elif sub == "SPELL_AURA_REMOVED":
            ps = self._ps(ev.dst_guid)
            if ps and ev.spell_name:
                ps.debuffs.pop(ev.spell_name, None)
                ps.buffs.pop(ev.spell_name, None)
                self._refresh_dr_window(ev)   # DR memory starts when CC fades
                if ev.spell_name.lower() == "drink":
                    ps.drinking = False
                elif ev.spell_name.lower() == "stealth":
                    ps.stealthed = False

        elif sub == "SPELL_CAST_SUCCESS":
            self._record_cooldown(ev)

        elif sub == "UNIT_DIED":
            ps = self._ps(ev.dst_guid)
            if ps and ps.alive:
                ps.alive = False
                ps.hp = 0.0
                ps.debuffs.clear()
                self.deaths.append(Death(t=ev.t, player=ps.name, team=ps.team))

    def _record_cooldown(self, ev) -> None:
        if not ev.src_guid.startswith("Player-"):
            return
        info = spells.cooldown_info(ev.spell_name)
        if not info or not info["cd"]:
            return
        ps = self._ps(ev.src_guid)
        target = None
        # Self-casts (dst == src) and untargeted casts ("nil") carry no useful
        # target - only record one when the cooldown was aimed at someone else.
        if ev.dst_guid and ev.dst_guid != ev.src_guid and ev.dst_name and ev.dst_name != "nil":
            tgt_ps = self._ps(ev.dst_guid)
            target = tgt_ps.name if tgt_ps else ev.dst_name.split("-", 1)[0]
        self.cooldowns_used.append(CooldownUse(
            t=ev.t, player=ps.name if ps else ev.src_name,
            team=ps.team if ps else "?",
            spell=ev.spell_name, category=info["category"],
            ready_at=ev.t + info["cd"], spell_id=ev.spell_id, target=target))

    def _take_snapshot(self, t: float) -> None:
        self.snapshots.append({
            "t": round(t, 1),
            "players": {ps.name: ps.snapshot() for ps in self.states.values()},
        })
