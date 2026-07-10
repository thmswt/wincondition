"""Stage 1 (assembly) - the raw Replay: metadata + roster + ordered events.

This wraps the parsed events with the minimum *observed* structure every later
stage needs, without inferring tactics:

  * gate-open time -> t=0 (relative seconds for every event)
  * roster: which GUIDs are players, their team, inferred class, and pets
  * arena map, duration, comps, winner (all read from the log, not guessed)

Nothing here decides "good" or "bad" play.
"""

from __future__ import annotations

import hashlib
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
    spec: Optional[str] = None  # spec id (e.g. "restoration"); best-effort (ARF >= 1.8)
    faction: Optional[str] = None  # "Alliance" | "Horde"; ArenaAnalytics-derived (ARF >= 1.9)
    race: Optional[str] = None     # e.g. "Night Elf"; ArenaAnalytics-derived (ARF >= 1.9)
    pets: set = field(default_factory=set)
    died_at: Optional[float] = None
    left_at: Optional[float] = None   # voluntarily left (ARF >= 1.5); see _detect_departures

    @property
    def server(self) -> Optional[str]:
        # Only cross-realm arenas (or "Realm-Region" clients) log a suffix on
        # the name; same-realm logs have none, so this is None rather than a
        # guess (ARF >= 1.7).
        return _server(self.full_name)

    def to_dict(self) -> dict:
        return {"guid": self.guid, "name": self.name, "class": self.cls,
                "spec": self.spec, "faction": self.faction, "race": self.race,
                "team": self.team, "diedAt": self.died_at,
                "leftAt": self.left_at, "server": self.server}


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
    # ArenaAnalytics-derived (ARF >= 1.9); None unless enriched, see
    # analyzer/arena_analytics.py: enrich_replay().
    match_type: Optional[str] = None      # "rated" | "skirmish" | "wargame"
    mmr: Optional[int] = None
    enemy_mmr: Optional[int] = None
    rating: Optional[int] = None          # personal ladder rating after this match
    rating_delta: Optional[int] = None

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

    def match_key(self) -> Optional[str]:
        """A stable identity key for "is this the same real match" (ARF >=
        1.6): the gate-open wall-clock instant (sub-second precision, tied to
        the in-match "Arena Preparation" removal) plus the sorted set of
        participant GUIDs. Both are exact and deterministic regardless of
        incidental byte differences between two uploads/re-ingests of the
        same match (e.g. a differently-placed segment boundary in a bigger
        log changing a leading/trailing noise line) - unlike a raw content
        hash, which would treat those as different matches. None if the log
        had no parseable gate-open moment (nothing to key on).
        """
        if self.gate_open_ts is None:
            return None
        roster = ",".join(sorted(self.players.keys()))
        raw = f"{self.gate_open_ts.isoformat()}|{roster}"
        return hashlib.sha256(raw.encode()).hexdigest()[:24]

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
            "matchKey": self.match_key(),
            "matchType": self.match_type,
            "mmr": self.mmr,
            "enemyMmr": self.enemy_mmr,
            "rating": self.rating,
            "ratingDelta": self.rating_delta,
        }

    def friendly_players(self) -> list[Player]:
        return [p for p in self.players.values() if p.team == "friendly"]

    def enemy_players(self) -> list[Player]:
        return [p for p in self.players.values() if p.team == "enemy"]


def _short(name: str) -> str:
    return name.split("-", 1)[0]


def _server(name: str) -> Optional[str]:
    """"Name-RealmName-Region" (e.g. "Bravo-Thunderstrike-EU") -> "Thunderstrike-EU";
    None when the log has no realm suffix (same-realm arena)."""
    _, sep, rest = name.partition("-")
    return rest if sep else None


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


# TBC arenas can be left voluntarily (the minimap "Leave Battleground" button,
# or /afk) exactly like leaving a battleground - the leaving player is
# teleported out instantly. There is no UNIT_DIED and no explicit "left the
# zone" event visible to another player's client: they simply stop appearing
# in any further event, as either source or target, for the rest of the
# match. A combatant who is still genuinely present essentially never goes
# this quiet while their team's fight is undecided - every heal tick, aura
# refresh, or incoming attack references them - so sustained silence with no
# recorded death is a reliable proxy for "left." Calibrated from an observed
# real departure (~3.9s of total silence before the match's last event).
DEPARTURE_SILENCE_SECONDS = 3.0

# Spec-signature detection considers both casts and aura applications, since
# some spec-defining talents are passive procs (e.g. Warrior Second Wind,
# Shaman Unleashed Rage) that never appear as a player cast.
SPEC_SIGNAL_EVENTS = ("SPELL_CAST_SUCCESS", "SPELL_AURA_APPLIED",
                     "SPELL_AURA_APPLIED_DOSE")


def _detect_departures(players: dict[str, Player], events: list[Event],
                       last_event_t: float) -> None:
    """Fill in ``Player.left_at`` for anyone who went silent before the
    match's last recorded moment without ever dying."""
    last_seen: dict[str, float] = {}
    for e in events:
        for g in (e.src_guid, e.dst_guid):
            if g in players:
                last_seen[g] = e.t
    for guid, p in players.items():
        if p.died_at is not None:
            continue
        seen = last_seen.get(guid)
        if seen is not None and last_event_t - seen >= DEPARTURE_SILENCE_SECONDS:
            p.left_at = seen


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

    # Spec inference: first spec-signature cast or aura wins, then locks
    # (mirrors sArena's SpecFinder - a talent-locked ability/proc, once seen,
    # can't un-happen). Casts only ever attribute to the caster (src); some
    # spec-defining buffs are logged with a pet as the source and the owning
    # player as the target (e.g. Warlock Soul Link, granted by the demon), so
    # aura events also check dst.
    for e in events:
        if e.subevent not in SPEC_SIGNAL_EVENTS or not e.spell_name:
            continue
        candidates = (e.src_guid,) if e.subevent == "SPELL_CAST_SUCCESS" \
            else (e.src_guid, e.dst_guid)
        for guid in candidates:
            p = players.get(guid)
            if p is None or p.cls is None or p.spec is not None:
                continue
            spec = classes_mod.spec_signature(p.cls, e.spell_name)
            if spec:
                p.spec = spec
                break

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

    # --- deaths, departures, winner, duration ------------------------------
    last_event_t = events[-1].t if events else 0.0
    for e in events:
        if e.subevent == "UNIT_DIED" and e.dst_guid in players:
            players[e.dst_guid].died_at = e.t
    _detect_departures(players, events, last_event_t)

    friendly = [p for p in players.values() if p.team == "friendly"]
    enemy = [p for p in players.values() if p.team == "enemy"]

    def _out(p: Player) -> bool:
        return p.died_at is not None or p.left_at is not None

    friendly_dead = friendly and all(p.died_at is not None for p in friendly)
    enemy_dead = enemy and all(p.died_at is not None for p in enemy)
    if enemy_dead and not friendly_dead:
        winner = "Friendly"
    elif friendly_dead and not enemy_dead:
        winner = "Enemy"
    else:
        # No full wipe on either side. A TBC arena only ever concludes via a
        # full wipe or a voluntary concession (the minimap "Leave
        # Battleground" button / `/afk`, same mechanic as leaving a
        # battleground) - there is no third way for a match to end. A
        # conceding player is teleported out instantly with no UNIT_DIED and
        # no event visible to another client marking their exit; they just
        # stop appearing, and because the match ends for *everyone* the
        # instant the last opposing player is accounted for, the winning
        # side goes quiet in the log at essentially the same moment too -
        # that shared silence is a side effect of the match ending, not
        # evidence the winning side also left. So per-player `left_at` is
        # kept as diagnostic metadata (surfaced in the ARF) but is *not*
        # used to independently decide this branch; only an asymmetry in
        # deaths, confirmed by an actual zone-change out of the arena
        # afterward (proof the match really concluded here rather than the
        # recording being cut off early), is trusted to infer a concession.
        winner = "Unknown"
        friendly_deaths = sum(1 for p in friendly if p.died_at is not None)
        enemy_deaths = sum(1 for p in enemy if p.died_at is not None)
        if (friendly_deaths > 0) != (enemy_deaths > 0):
            last_death_t = max(p.died_at for p in players.values() if p.died_at is not None)
            left_arena = any(e.subevent == "ZONE_CHANGE" and e.t > last_death_t for e in events)
            if left_arena:
                winner = "Enemy" if friendly_deaths > 0 else "Friendly"
        elif friendly and enemy and all(_out(p) for p in friendly) and all(_out(p) for p in enemy):
            # No deaths at all on either side, yet the match still ended -
            # only possible if someone conceded. Fall back to departure
            # timing here since there's no death asymmetry to lean on.
            friendly_left_first = min(p.left_at for p in friendly if p.left_at is not None)
            enemy_left_first = min(p.left_at for p in enemy if p.left_at is not None)
            if friendly_left_first < enemy_left_first:
                winner = "Enemy"
            elif enemy_left_first < friendly_left_first:
                winner = "Friendly"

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
