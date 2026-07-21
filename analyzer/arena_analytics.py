"""ArenaAnalytics addon SavedVariables — a second, optional raw data source.

Faction, race, rated-vs-skirmish, MMR, and personal ladder rating are never
in the WoW combat log (TBC Classic has no `ARENA_MATCH_START`/
`COMBATANT_INFO` — see CLAUDE.md). The "ArenaAnalytics" in-game addon
records exactly this, per match, in its SavedVariables file. This module
parses that file and correlates its entries against an already-built
`analyzer.replay.Replay` by gate-open timestamp + roster overlap.

Purely additive: nothing here is required for the core pipeline. A player
or match with no confident correlation just keeps every new field `None`,
same "unknown falls through as untyped" principle CLAUDE.md already
documents for the spell DB.

Schema reverse-engineered directly from the addon's Lua source (not
guessed), constants reproduced below with their exact source citations:
  - `Source/ArenaMatch.lua:19-60` — match/player fields are keyed by
    **negative integer** Lua table indices, not strings (e.g. `match[-7]` =
    `mmr`, `player[-2]` = `race`).
  - `Source/Data/ArenaInternalIDs.lua:136-168` — race IDs (odd = Alliance,
    even = Horde, `Internal:GetRaceFaction`, line 224-231).
  - `Source/Data/ArenaInternalIDs.lua:56-81` — map IDs.
  - Player names/realms are deduplicated: a player table stores an index
    into the root table's `.names[]`/`.realms[]`, not the string itself.
  - `rated_info`/`stats` are compact pipe-strings (e.g. `"||1600"` =
    rating,ratingDelta empty, mmr=1600, mmrDelta omitted) — trailing fields
    are dropped entirely, not present as empty segments.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Stage A — a small Lua table-literal parser. Not general Lua: scoped
# exactly to what WoW's SavedVariables writer emits (nested `{...}`
# literals, `[key]=value` and bare positional entries, string/number/
# boolean literals, trailing commas, no functions/metatables/comments).
# ---------------------------------------------------------------------------


class LuaParseError(ValueError):
    """Raised when the SavedVariables text doesn't match the expected
    machine-serialized subset of Lua table-literal syntax."""


_TOKEN_RE = re.compile(r"""
    (?P<ws>\s+)
  | (?P<lbrace>\{)
  | (?P<rbrace>\})
  | (?P<lbracket>\[)
  | (?P<rbracket>\])
  | (?P<equals>=)
  | (?P<comma>,)
  | (?P<string>"(?:\\.|[^"\\])*")
  | (?P<number>-?\d+\.?\d*(?:[eE][+-]?\d+)?)
  | (?P<ident>[A-Za-z_][A-Za-z0-9_]*)
""", re.VERBOSE)

_ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "r": "\r"}


def _unescape(raw: str) -> str:
    """`raw` includes the surrounding quotes."""
    body = raw[1:-1]
    out: list[str] = []
    i = 0
    while i < len(body):
        c = body[i]
        if c == "\\" and i + 1 < len(body):
            out.append(_ESCAPES.get(body[i + 1], body[i + 1]))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _number(raw: str) -> int | float:
    return float(raw) if ("." in raw or "e" in raw.lower()) else int(raw)


def _tokenize(text: str):
    pos, n = 0, len(text)
    while pos < n:
        m = _TOKEN_RE.match(text, pos)
        if not m:
            raise LuaParseError(f"unexpected character {text[pos]!r} at offset {pos}")
        pos = m.end()
        if m.lastgroup != "ws":
            yield m.lastgroup, m.group()


class _Parser:
    """Recursive-descent over a pre-tokenized stream. One lookahead token."""

    def __init__(self, text: str):
        self._tokens = list(_tokenize(text))
        self._i = 0

    def _peek(self):
        return self._tokens[self._i] if self._i < len(self._tokens) else (None, None)

    def _next(self):
        tok = self._peek()
        self._i += 1
        return tok

    def _expect(self, kind: str) -> str:
        k, v = self._next()
        if k != kind:
            raise LuaParseError(f"expected {kind!r}, got {k}:{v!r} (token {self._i})")
        return v

    def parse_value(self) -> Any:
        kind, val = self._peek()
        if kind == "lbrace":
            return self.parse_table()
        if kind == "string":
            self._next()
            return _unescape(val)
        if kind == "number":
            self._next()
            return _number(val)
        if kind == "ident":
            self._next()
            if val == "true":
                return True
            if val == "false":
                return False
            if val == "nil":
                return None
            raise LuaParseError(f"unexpected identifier {val!r}")
        raise LuaParseError(f"unexpected token {kind}:{val!r} (token {self._i})")

    def parse_table(self) -> dict[Any, Any]:
        """A Lua table literal -> a Python dict. Bare positional entries
        get auto-incrementing 1-based integer keys (Lua's own array-part
        semantics); explicit `[key]=value` entries use that key verbatim.
        Always returned as a dict (never a list) — callers that expect a
        plain array read `.values()`, since these tables are never sparse."""
        self._expect("lbrace")
        result: dict[Any, Any] = {}
        auto_idx = 1
        while True:
            kind, _ = self._peek()
            if kind == "rbrace":
                self._next()
                return result
            if kind == "lbracket":
                self._next()
                key_kind, key_val = self._next()
                if key_kind == "number":
                    key: Any = _number(key_val)
                elif key_kind == "string":
                    key = _unescape(key_val)
                else:
                    raise LuaParseError(f"bad table key token {key_kind}:{key_val!r}")
                self._expect("rbracket")
                self._expect("equals")
                result[key] = self.parse_value()
            else:
                result[auto_idx] = self.parse_value()
                auto_idx += 1
            kind, _ = self._peek()
            if kind == "comma":
                self._next()  # trailing comma before '}' is handled by the next loop iteration
            elif kind == "rbrace":
                self._next()
                return result
            else:
                raise LuaParseError(f"expected ',' or '}}', got {kind} (token {self._i})")


def parse_saved_variables(path: str | Path) -> dict[Any, Any]:
    """Parse the `ArenaAnalyticsDB` table out of a SavedVariables file.
    Ignores everything else in the file (`ArenaAnalyticsTransientDB` etc.
    are per-session scratch state, not persistent match history)."""
    text = Path(path).read_text(encoding="utf-8")
    marker = "ArenaAnalyticsDB = "
    try:
        start = text.index(marker) + len(marker)
    except ValueError:
        raise LuaParseError(f"no 'ArenaAnalyticsDB' table found in {path}")
    return _Parser(text[start:]).parse_table()


# ---------------------------------------------------------------------------
# Stage B — schema: negative-index field keys + ID tables, reverse-
# engineered from the addon's Lua source (see module docstring).
# ---------------------------------------------------------------------------

_MATCH_KEYS = {
    "date": 0, "duration": -1, "map": -2, "bracket": -3, "match_type": -4,
    "rating": -5, "rating_delta": -6, "mmr": -7, "enemy_mmr": -10, "won": -13,
    "team": -14, "enemy_team": -15,
}
_PLAYER_KEYS = {"name": 0, "realm": -1, "race": -2, "is_self": -5, "rated_info": -7}

_BRACKETS = {1: "2v2", 2: "3v3", 3: "5v5", 4: "shuffle"}
_MATCH_TYPES = {1: "rated", 2: "skirmish", 3: "wargame"}

# Source/Data/ArenaInternalIDs.lua:136-168 (addonRaceIDs) - odd id =
# Alliance, even id = Horde (Internal:GetRaceFaction, lines 224-231).
_RACES = {
    1: "Human", 3: "Dwarf", 5: "Night Elf", 7: "Gnome", 9: "Draenei",
    11: "Worgen", 13: "Pandaren", 15: "Dracthyr", 17: "Void Elf",
    19: "Lightforged Draenei", 21: "Dark Iron Dwarf", 23: "Earthen",
    25: "Kul Tiran", 27: "Mechagnome", 29: "Haranir",
    2: "Orc", 4: "Undead", 6: "Tauren", 8: "Troll", 10: "Blood Elf",
    12: "Goblin", 14: "Pandaren", 16: "Dracthyr", 18: "Nightborne",
    20: "Highmountain Tauren", 22: "Mag'har Orc", 24: "Earthen",
    26: "Zandalari Troll", 28: "Vulpera", 30: "Haranir",
}

# Source/Data/ArenaInternalIDs.lua:56-81 (Internal.addonMapIDs).
_MAPS = {
    1: "Blade's Edge Arena", 2: "Ruins of Lordaeron", 3: "Nagrand Arena",
    4: "Ring of Valor", 5: "Dalaran Arena", 6: "The Tiger's Peak",
    7: "Tol'Viron Arena", 8: "Ashamane's Fall", 9: "Black Rook Hold Arena",
    10: "Hook Point", 11: "Kul Tiras Arena", 12: "Mugambala",
    13: "The Robodrome", 14: "Empyrean Domain", 15: "Enigma Crucible",
    16: "Maldraxxus Coliseum", 17: "Nokhudon Proving Grounds",
    18: "Cage of Carnage",
}


def _race_faction(race_id: int | None) -> str | None:
    if race_id is None:
        return None
    return "Alliance" if race_id % 2 == 1 else "Horde"


def _split_compact(s: str | None, n: int) -> list[str | None]:
    """Replicates the addon's `strsplit('|', s, n)` compaction: an empty
    segment between two present ones is kept (as None here), but fields
    trailing the last present one are simply absent from the string
    entirely (also None here) rather than written out as empty segments."""
    if not s:
        return [None] * n
    parts = s.split("|")
    parts += [None] * (n - len(parts))
    return [p if p not in (None, "") else None for p in parts[:n]]


def _decode_player(raw: dict, names: dict, realms: dict) -> dict:
    name_idx = raw.get(_PLAYER_KEYS["name"])
    realm_idx = raw.get(_PLAYER_KEYS["realm"])
    race_id = raw.get(_PLAYER_KEYS["race"])
    rating, _rating_delta, mmr, _mmr_delta = _split_compact(
        raw.get(_PLAYER_KEYS["rated_info"]), 4)
    return {
        "name": names.get(name_idx) if name_idx is not None else None,
        "realm": realms.get(realm_idx) if realm_idx is not None else None,
        "race": _RACES.get(race_id),
        "faction": _race_faction(race_id),
        "isSelf": bool(raw.get(_PLAYER_KEYS["is_self"])),
        "mmr": int(mmr) if mmr is not None else None,
        "rating": int(rating) if rating is not None else None,
    }


def _decode_match(raw: dict, names: dict, realms: dict) -> dict:
    team = [_decode_player(p, names, realms)
            for p in (raw.get(_MATCH_KEYS["team"]) or {}).values()]
    enemy_team = [_decode_player(p, names, realms)
                  for p in (raw.get(_MATCH_KEYS["enemy_team"]) or {}).values()]
    won = raw.get(_MATCH_KEYS["won"])
    return {
        "date": raw.get(_MATCH_KEYS["date"]),
        "duration": raw.get(_MATCH_KEYS["duration"]),
        "map": _MAPS.get(raw.get(_MATCH_KEYS["map"])),
        "bracket": _BRACKETS.get(raw.get(_MATCH_KEYS["bracket"])),
        "matchType": _MATCH_TYPES.get(raw.get(_MATCH_KEYS["match_type"])),
        "rating": raw.get(_MATCH_KEYS["rating"]),
        "ratingDelta": raw.get(_MATCH_KEYS["rating_delta"]),
        "mmr": raw.get(_MATCH_KEYS["mmr"]),
        "enemyMmr": raw.get(_MATCH_KEYS["enemy_mmr"]),
        # "team" (the recording player's own side) won/lost - not present on
        # every entry (e.g. some skirmish/wargame rows), so stay None rather
        # than guess. Empirically verified: [-13]==1 lines up with a positive
        # ratingDelta in 423/425 sampled matches and ==0 with a negative
        # delta in 330/387 - not documented in the addon, reverse-engineered
        # from a real SavedVariables file.
        "won": bool(won) if won is not None else None,
        "team": team,
        "enemyTeam": enemy_team,
    }


def load_matches(path: str | Path) -> list[dict]:
    """Every recorded ArenaAnalytics match, decoded and ready for
    correlation via `find_match()`. Order matches the file (oldest first)."""
    root = parse_saved_variables(path)
    names = root.get("names") or {}
    realms = root.get("realms") or {}
    return [
        _decode_match(val, names, realms)
        for key, val in root.items()
        if isinstance(key, int) and isinstance(val, dict)
    ]


# ---------------------------------------------------------------------------
# Stage C — correlation + enrichment.
# ---------------------------------------------------------------------------


def _roster_overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def find_match(aa_matches: list[dict], replay, tolerance_seconds: float = 90.0,
               min_overlap: float = 0.5) -> dict | None:
    """Best-matching AA entry for `replay` (an `analyzer.replay.Replay`), or
    `None` if nothing correlates confidently.

    Gate-open time is the anchor: the addon's `date` is set to `time()` at
    the exact moment the arena gates open (same event `Replay.gate_open_ts`
    is built from), so both are the same physical wall-clock instant in
    principle — in practice a quick-concession match can see the addon's
    capture and the combat log's diverge by up to ~1 minute (verified
    against a real 51s-off match with an exact 4-player roster match on
    both sides), hence the generous window. Full roster-overlap scoring
    (not just the time gate) is what actually protects against a false
    match here — two different real matches with the same exact 4 player
    names within any realistic window is not a real risk. Assumes the
    combat log and the AA data were recorded by the same character — true
    for this tool's single-account, single-install design — so friendly
    always compares against `team` and enemy against `enemy_team`, no
    orientation-swap detection.
    """
    if replay.gate_open_ts is None:
        return None
    target_epoch = time.mktime(replay.gate_open_ts.timetuple())
    friendly_names = {p.name.lower() for p in replay.friendly_players()}
    enemy_names = {p.name.lower() for p in replay.enemy_players()}

    best, best_score = None, 0.0
    for m in aa_matches:
        if m["date"] is None or abs(m["date"] - target_epoch) > tolerance_seconds:
            continue
        aa_friendly = {p["name"].lower() for p in m["team"] if p["name"]}
        aa_enemy = {p["name"].lower() for p in m["enemyTeam"] if p["name"]}
        score = (_roster_overlap(friendly_names, aa_friendly) +
                 _roster_overlap(enemy_names, aa_enemy)) / 2
        if score > best_score:
            best, best_score = m, score
    return best if best_score >= min_overlap else None


def enrich_replay(replay, aa_match: dict) -> None:
    """Sets `Player.faction`/`.race` on every roster player resolvable
    against `aa_match`, and match-level `matchType`/`mmr`/`enemyMmr`/
    `rating`/`ratingDelta` on `replay`. Fields for players/matches that
    don't resolve stay at their default `None` — never guessed.

    Also backfills `replay.winner` from the addon's own recorded result
    when the log-derived heuristic (see `replay.py`'s winner branch) came
    back `"Unknown"` - a truncated/interrupted combat log has no way to
    reconstruct a concession the log never captured, but the addon recorded
    it live from the client's own arena-end event. Never overrides a
    winner the log-based pass already resolved confidently, so this is
    purely additive."""
    def _apply(players, aa_players):
        by_name = {p["name"].lower(): p for p in aa_players if p["name"]}
        for p in players:
            aa_p = by_name.get(p.name.lower())
            if aa_p:
                p.faction = aa_p["faction"]
                p.race = aa_p["race"]

    _apply(replay.friendly_players(), aa_match["team"])
    _apply(replay.enemy_players(), aa_match["enemyTeam"])

    replay.match_type = aa_match["matchType"]
    replay.mmr = aa_match["mmr"]
    replay.enemy_mmr = aa_match["enemyMmr"]
    replay.rating = aa_match["rating"]
    replay.rating_delta = aa_match["ratingDelta"]

    if replay.winner == "Unknown" and aa_match["won"] is not None:
        replay.winner = "Friendly" if aa_match["won"] else "Enemy"
