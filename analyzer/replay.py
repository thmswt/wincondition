"""Stage 1 (assembly) - the raw Replay: metadata + roster + ordered events.

This wraps the parsed events with the minimum *observed* structure every later
stage needs, without inferring tactics:

  * gate-open time -> t=0 (relative seconds for every event)
  * roster: which GUIDs are players, their team, inferred class, and pets
  * arena map, duration, comps, winner (all read from the log, not guessed)

Nothing here decides "good" or "bad" play.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Optional

from . import parser
from .parser import (Event, FLAG_REACTION_FRIENDLY, FLAG_REACTION_HOSTILE,
                     FLAG_TYPE_PLAYER)
from . import classes as classes_mod
from . import spells


@dataclass
class Player:
    guid: str
    name: str                 # short name (realm stripped)
    full_name: str
    team: str = "?"           # "friendly" | "enemy"
    cls: Optional[str] = None
    pets: set = field(default_factory=set)
    died_at: Optional[float] = None

    def to_dict(self) -> dict:
        return {"guid": self.guid, "name": self.name, "class": self.cls,
                "team": self.team, "diedAt": self.died_at}


@dataclass
class Replay:
    events: list[Event]
    players: dict[str, Player]            # by guid
    pet_owner: dict[str, str]             # pet guid -> owner guid
    map_name: str
    gate_open_ts: object                  # datetime of t=0
    duration: float
    friendly_comp: str
    enemy_comp: str
    winner: str                           # "Friendly" | "Enemy" | "Unknown"

    def player_by_name(self, name: str) -> Optional[Player]:
        for p in self.players.values():
            if p.name == name or p.full_name == name:
                return p
        return None

    def team_of(self, guid: str) -> Optional[str]:
        p = self.players.get(guid)
        if p:
            return p.team
        owner = self.pet_owner.get(guid)
        if owner and owner in self.players:
            return self.players[owner].team
        return None

    def metadata(self) -> dict:
        # Match date/time come from the gate-open wall-clock (t=0). The log
        # format always carries both, but stay null-safe for a log with no
        # parseable events.
        ts = self.gate_open_ts
        # Same order as the comp string (_comp_key) so a UI rendering one
        # class-glyph per player lines up with "LD"/"RP"/etc, not raw log order.
        order = classes_mod.comp_order()
        ordered = sorted(
            self.players.values(),
            key=lambda p: order.index(p.cls) if p.cls in order else 99,
        )
        return {
            "map": self.map_name,
            "date": ts.strftime("%Y-%m-%d") if ts is not None else None,
            "time": ts.strftime("%H:%M") if ts is not None else None,
            "duration": round(self.duration, 1),
            "friendlyComp": self.friendly_comp,
            "enemyComp": self.enemy_comp,
            "winner": self.winner,
            "bracket": f"{len(self.friendly_players())}v{len(self.enemy_players())}",
            "players": [p.to_dict() for p in ordered],
        }

    def friendly_players(self) -> list[Player]:
        return [p for p in self.players.values() if p.team == "friendly"]

    def enemy_players(self) -> list[Player]:
        return [p for p in self.players.values() if p.team == "enemy"]


def _short(name: str) -> str:
    return name.split("-", 1)[0]


def comp_key(classes: list[str]) -> str:
    """Class list -> stable comp letter code (e.g. ["WARLOCK","DRUID"] -> "LD").

    Public so other modules (e.g. the backend's comps knowledge base) can derive
    the same comp codes without duplicating class data. Thin delegation to
    analyzer.classes, the canonical source (classes.json).
    """
    return classes_mod.comp_key(classes)


_comp_key = comp_key  # internal alias, kept for readability at call sites below


def _find_gate_open(events: list[Event]):
    """t=0 = when Arena Preparation falls off the players (gates open).

    Falls back to the first hostile combat action if the buff isn't logged.
    """
    prep_removals = [e.ts for e in events
                     if e.subevent == "SPELL_AURA_REMOVED"
                     and e.spell_name == "Arena Preparation"
                     and e.src_flags & FLAG_TYPE_PLAYER]
    if prep_removals:
        return max(prep_removals)
    for e in events:
        if e.subevent.endswith("_DAMAGE") and e.src_flags & FLAG_REACTION_HOSTILE:
            return e.ts
    return events[0].ts if events else None


def build_replay(path: str) -> Replay:
    events = list(parser.parse_file(path))

    # --- roster: players, teams, pets -------------------------------------
    players: dict[str, Player] = {}
    pet_owner: dict[str, str] = {}
    class_votes: dict[str, Counter] = defaultdict(Counter)

    def note_player(guid: str, name: str, flags: int):
        if not guid.startswith("Player-"):
            return
        p = players.get(guid)
        if p is None:
            p = Player(guid=guid, name=_short(name), full_name=name)
            players[guid] = p
        if p.team == "?":
            if flags & FLAG_REACTION_FRIENDLY:
                p.team = "friendly"
            elif flags & FLAG_REACTION_HOSTILE:
                p.team = "enemy"

    for e in events:
        if e.src_guid.startswith("Player-"):
            note_player(e.src_guid, e.src_name, e.src_flags)
        if e.dst_guid.startswith("Player-"):
            note_player(e.dst_guid, e.dst_name, e.dst_flags)
        # Pet ownership from the summon event and the advanced owner field.
        if e.subevent == "SPELL_SUMMON" and e.src_guid.startswith("Player-"):
            pet_owner[e.dst_guid] = e.src_guid
        if e.advanced and e.advanced.owner_guid.startswith("Player-"):
            if e.advanced.info_guid.startswith("Pet-"):
                pet_owner[e.advanced.info_guid] = e.advanced.owner_guid
        # Class inference from signature casts by players.
        if e.subevent == "SPELL_CAST_SUCCESS" and e.spell_name:
            cls = spells.class_signature(e.spell_name)
            if cls and e.src_guid.startswith("Player-"):
                class_votes[e.src_guid][cls] += 1

    for guid, votes in class_votes.items():
        if guid in players and votes:
            players[guid].cls = votes.most_common(1)[0][0]
    for pet_guid, owner in pet_owner.items():
        if owner in players:
            players[owner].pets.add(pet_guid)

    # --- drop bystanders: a bigger log can carry other same-faction players
    # briefly visible nearby (queue room, zoning through Stormwind, ...) with
    # a real friendly/hostile reaction flag but no actual part in this match.
    # A genuine participant always trades at least one event directly with
    # the other team; anyone who never does gets dropped from the roster.
    def _team_side(guid: str) -> Optional[str]:
        if guid in players:
            return players[guid].team
        owner = pet_owner.get(guid)
        return players[owner].team if owner in players else None

    in_combat: set = set()
    for e in events:
        src_side = _team_side(e.src_guid)
        dst_side = _team_side(e.dst_guid)
        if src_side in ("friendly", "enemy") and dst_side in ("friendly", "enemy") \
                and src_side != dst_side:
            in_combat.add(e.src_guid if e.src_guid in players else pet_owner.get(e.src_guid))
            in_combat.add(e.dst_guid if e.dst_guid in players else pet_owner.get(e.dst_guid))

    confirmed_friendly = any(g in players and players[g].team == "friendly" for g in in_combat)
    confirmed_enemy = any(g in players and players[g].team == "enemy" for g in in_combat)
    if confirmed_friendly and confirmed_enemy:
        players = {g: p for g, p in players.items() if g in in_combat}

    # --- relative time ----------------------------------------------------
    gate_ts = _find_gate_open(events)
    for e in events:
        e.t = (e.ts - gate_ts).total_seconds() if gate_ts else 0.0

    # --- deaths, winner, duration ----------------------------------------
    last_event_t = events[-1].t if events else 0.0
    for e in events:
        if e.subevent == "UNIT_DIED" and e.dst_guid in players:
            players[e.dst_guid].died_at = e.t

    friendly = [p for p in players.values() if p.team == "friendly"]
    enemy = [p for p in players.values() if p.team == "enemy"]
    friendly_dead = friendly and all(p.died_at is not None for p in friendly)
    enemy_dead = enemy and all(p.died_at is not None for p in enemy)
    if enemy_dead and not friendly_dead:
        winner = "Friendly"
    elif friendly_dead and not enemy_dead:
        winner = "Enemy"
    else:
        # Not a full wipe on either side - normally ambiguous. But TBC arena
        # instances only release players via an automatic teleport-out when
        # the match concludes (win/loss/draw); there's no voluntary exit. So
        # if exactly one side has taken a death and the log leaves the arena
        # map afterward with no further hostile action between the teams,
        # the match ended there - the side with zero deaths won even though
        # its opponent didn't fully wipe (e.g. a healer who outlived their
        # teammate but the recording stopped once the match actually ended).
        winner = "Unknown"
        friendly_deaths = sum(1 for p in friendly if p.died_at is not None)
        enemy_deaths = sum(1 for p in enemy if p.died_at is not None)
        if (friendly_deaths > 0) != (enemy_deaths > 0):
            last_death_t = max(p.died_at for p in players.values()
                               if p.died_at is not None)
            left_arena = any(e.subevent == "ZONE_CHANGE" and e.t > last_death_t
                             for e in events)
            no_more_pvp = not any(
                e.t > last_death_t and _team_side(e.src_guid) in ("friendly", "enemy")
                and _team_side(e.dst_guid) in ("friendly", "enemy")
                and _team_side(e.src_guid) != _team_side(e.dst_guid)
                for e in events)
            if left_arena and no_more_pvp:
                winner = "Enemy" if friendly_deaths > 0 else "Friendly"

    death_ts = [p.died_at for p in players.values() if p.died_at is not None]
    duration = max(death_ts) if death_ts else last_event_t

    # --- map + comps ------------------------------------------------------
    map_name = "Unknown"
    for e in events:
        if e.subevent == "ZONE_CHANGE":
            meta = e.extra.get("meta", [])
            if len(meta) >= 2:
                map_name = meta[1]
            break

    friendly_comp = _comp_key([p.cls for p in friendly if p.cls])
    enemy_comp = _comp_key([p.cls for p in enemy if p.cls])

    return Replay(events=events, players=players, pet_owner=pet_owner,
                  map_name=map_name, gate_open_ts=gate_ts, duration=duration,
                  friendly_comp=friendly_comp, enemy_comp=enemy_comp,
                  winner=winner)
