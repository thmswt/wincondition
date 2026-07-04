"""Stage 1 - Raw combat log parser.

Turns each line of a TBC Classic (2.5.x) *advanced* combat log into a
structured ``Event``. The goal of this stage is fidelity, not interpretation:
we preserve timestamps, ordering, GUIDs, spell IDs and source/target exactly
as logged, and we additionally decode the advanced-parameter block (hp%, power,
position, facing) because the user enabled advanced logging.

Line shape (two spaces separate the timestamp from the CSV payload):

    6/23/2026 19:18:48.0932  SPELL_AURA_APPLIED,<src guid>,"<src name>",...

CSV layout per event:

    <subevent>, <8 base params>, <prefix params>, [advanced 18 params], <suffix params>

  base    : srcGUID, srcName, srcFlags, srcRaidFlags, dstGUID, dstName, dstFlags, dstRaidFlags
  prefix  : SWING_*           -> none
            ENVIRONMENTAL_*   -> environmentalType
            UNIT_*/PARTY_KILL -> none
            everything else   -> spellId, spellName, spellSchool
  advanced: present when the event carries unit info. Detected structurally
            (block[0] and block[1] are GUID-like). 18 fields in this client:
            infoGUID, ownerGUID, hp%, hpMax(=100), attackPower, spellPower,
            armor, _, _, _, power, powerMax, powerType, x, y, _, facing, level
  suffix  : depends on the event (amount, auraType, missType, ...)

The advanced HP is logged as a percentage (hpMax is always 100), which is
exactly what the state engine and IMPLEMENTATION.md want.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterator, Optional

# --- combat log object flags (the bits we actually use) ---------------------
FLAG_AFFILIATION_MINE = 0x1
FLAG_AFFILIATION_PARTY = 0x2
FLAG_REACTION_FRIENDLY = 0x10
FLAG_REACTION_HOSTILE = 0x40
FLAG_TYPE_PLAYER = 0x400
FLAG_TYPE_PET = 0x1000

_GUID_RE = re.compile(r"^(Player|Pet|Creature|Vehicle|GameObject|BattlePet|Item)-")
_ZERO_GUID = "0000000000000000"

# Advanced block length for this client (see module docstring).
_ADV_LEN = 18

# Events that never carry a spell prefix.
_NO_PREFIX = {
    "SWING_DAMAGE", "SWING_DAMAGE_LANDED", "SWING_MISSED",
    "UNIT_DIED", "UNIT_DESTROYED", "UNIT_DISSIPATES", "PARTY_KILL",
}


def _is_guid(token: str) -> bool:
    return token == _ZERO_GUID or bool(_GUID_RE.match(token))


def _split_csv(payload: str) -> list[str]:
    """Split a combat-log CSV line, honouring double-quoted fields.

    Quotes are stripped from the returned values. WoW does not escape quotes
    inside names, and names never contain commas, so a simple state machine is
    enough and far faster than the ``csv`` module on a 7 MB file.
    """
    out: list[str] = []
    buf: list[str] = []
    in_quotes = False
    for ch in payload:
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == "," and not in_quotes:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    out.append("".join(buf))
    return out


def _to_float(token: str) -> Optional[float]:
    try:
        return float(token)
    except (TypeError, ValueError):
        return None


@dataclass
class Advanced:
    """Decoded advanced-parameter block (unit state at event time)."""

    info_guid: str
    owner_guid: str
    hp: Optional[float]          # percent (0-100)
    power: Optional[float]
    power_max: Optional[float]
    power_type: Optional[int]
    x: Optional[float]
    y: Optional[float]
    facing: Optional[float]

    @classmethod
    def parse(cls, block: list[str]) -> "Advanced":
        return cls(
            info_guid=block[0],
            owner_guid=block[1],
            hp=_to_float(block[2]),
            power=_to_float(block[10]),
            power_max=_to_float(block[11]),
            power_type=int(block[12]) if block[12].lstrip("-").isdigit() else None,
            x=_to_float(block[13]),
            y=_to_float(block[14]),
            facing=_to_float(block[16]),
        )


@dataclass
class Event:
    """One parsed combat-log line. Immutable source-of-truth record."""

    line_no: int
    ts: datetime               # wall-clock timestamp
    t: float = 0.0             # seconds since gate open (filled in by replay)
    subevent: str = ""

    src_guid: str = ""
    src_name: str = ""
    src_flags: int = 0
    dst_guid: str = ""
    dst_name: str = ""
    dst_flags: int = 0

    spell_id: Optional[int] = None
    spell_name: Optional[str] = None
    spell_school: Optional[int] = None

    advanced: Optional[Advanced] = None
    # Suffix fields decoded per-event (amount, aura_type, miss_type, ...).
    extra: dict = field(default_factory=dict)

    raw: str = ""              # original line, preserved verbatim

    # -- convenience -----------------------------------------------------
    @property
    def amount(self) -> Optional[int]:
        return self.extra.get("amount")

    @property
    def aura_type(self) -> Optional[str]:
        return self.extra.get("aura_type")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        spell = f" {self.spell_name!r}" if self.spell_name else ""
        return (f"<Event t={self.t:.1f} {self.subevent} "
                f"{self.src_name or '-'} -> {self.dst_name or '-'}{spell}>")


_TS_RE = re.compile(r"^(\d+/\d+/\d{4})\s+(\d+:\d+:\d+\.\d+)\s{2}(.*)$")


def _parse_timestamp(date_s: str, time_s: str) -> datetime:
    # e.g. 6/23/2026 19:18:48.0932  (the fractional part is .1234 -> ms-ish)
    sec, frac = time_s.split(".")
    micros = int(frac.ljust(6, "0")[:6])
    base = datetime.strptime(f"{date_s} {sec}", "%m/%d/%Y %H:%M:%S")
    return base.replace(microsecond=micros)


def _prefix_len(subevent: str) -> int:
    if subevent.startswith("SWING_"):
        return 0
    if subevent.startswith("ENVIRONMENTAL_"):
        return 1
    if subevent in _NO_PREFIX:
        return 0
    return 3  # SPELL_*, RANGE_*, DAMAGE_SHIELD, DAMAGE_SPLIT, ...


def _decode_suffix(subevent: str, suffix: list[str], ev: Event) -> None:
    """Decode the trailing, event-specific parameters into ``ev.extra``."""
    def num(i: int) -> Optional[int]:
        if i < len(suffix):
            v = _to_float(suffix[i])
            return int(v) if v is not None else None
        return None

    # NOTE: in this client's damage/heal suffixes the *second* field duplicates
    # the amount (unmitigated/base amount), so overkill/overhealing live at
    # index 2, not 1. Layout per sample:
    #   DAMAGE: amount, baseAmount, overkill, school, resisted, blocked,
    #           absorbed, critical, glancing, crushing
    #   HEAL  : amount, baseAmount, overhealing, absorbed, critical
    if subevent.endswith("_DAMAGE") or subevent in ("DAMAGE_SHIELD", "DAMAGE_SPLIT"):
        ev.extra["amount"] = num(0)
        ev.extra["overkill"] = num(2)
        ev.extra["critical"] = suffix[7] == "1" if len(suffix) > 7 else False
    elif subevent.endswith("_HEAL"):
        ev.extra["amount"] = num(0)
        ev.extra["overhealing"] = num(2)
        ev.extra["absorbed"] = num(3)
        ev.extra["critical"] = suffix[4] == "1" if len(suffix) > 4 else False
    elif subevent.endswith("_MISSED"):
        ev.extra["miss_type"] = suffix[0] if suffix else None
    elif subevent.endswith("_ENERGIZE"):
        # energize has no duplicate field: amount, overEnergize, powerType, max
        ev.extra["amount"] = num(0)
        ev.extra["power_type"] = num(2)
    elif subevent.endswith("_DOSE"):  # AURA_APPLIED_DOSE / AURA_REMOVED_DOSE
        ev.extra["aura_type"] = suffix[0] if suffix else None
        ev.extra["amount"] = num(1)
    elif subevent.startswith("SPELL_AURA_"):
        ev.extra["aura_type"] = suffix[0] if suffix else None
    elif subevent in ("SPELL_INTERRUPT", "SPELL_DISPEL", "SPELL_DISPEL_FAILED",
                      "SPELL_STOLEN", "SPELL_AURA_BROKEN_SPELL"):
        # extraSpellId, extraSpellName, extraSpellSchool [, auraType]
        ev.extra["extra_spell_id"] = num(0)
        ev.extra["extra_spell_name"] = suffix[1] if len(suffix) > 1 else None
        if len(suffix) > 3:
            ev.extra["aura_type"] = suffix[3]
    elif subevent == "SPELL_CAST_FAILED":
        ev.extra["failed_type"] = suffix[0] if suffix else None


def parse_line(line: str, line_no: int) -> Optional[Event]:
    """Parse a single raw combat-log line into an ``Event`` (or None)."""
    m = _TS_RE.match(line.rstrip("\r\n"))
    if not m:
        return None
    date_s, time_s, payload = m.groups()
    fields = _split_csv(payload)
    subevent = fields[0]

    ev = Event(line_no=line_no, ts=_parse_timestamp(date_s, time_s),
               subevent=subevent, raw=line.rstrip("\r\n"))

    # Meta lines (COMBAT_LOG_VERSION, ZONE_CHANGE, ...) have no base params.
    if len(fields) < 9 or not (_is_guid(fields[1]) or fields[1] == _ZERO_GUID):
        ev.extra["meta"] = fields[1:]
        return ev

    ev.src_guid = fields[1]
    ev.src_name = fields[2]
    ev.src_flags = int(fields[3], 16) if fields[3].startswith("0x") else 0
    ev.dst_guid = fields[5]
    ev.dst_name = fields[6]
    ev.dst_flags = int(fields[7], 16) if fields[7].startswith("0x") else 0

    idx = 9  # first field after the 8 base params
    plen = _prefix_len(subevent)
    if plen == 3 and idx + 2 < len(fields):
        sid = fields[idx]
        ev.spell_id = int(sid) if sid.isdigit() else None
        ev.spell_name = fields[idx + 1]
        ev.spell_school = int(fields[idx + 2], 16) if fields[idx + 2].startswith("0x") else None
    idx += plen

    # Advanced block: present iff the next two tokens are both GUID-like.
    if (idx + _ADV_LEN <= len(fields)
            and _is_guid(fields[idx]) and _is_guid(fields[idx + 1])):
        ev.advanced = Advanced.parse(fields[idx:idx + _ADV_LEN])
        idx += _ADV_LEN

    _decode_suffix(subevent, fields[idx:], ev)
    return ev


def parse_file(path: str) -> Iterator[Event]:
    """Yield ``Event`` objects for every parseable line in ``path``."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line_no, line in enumerate(fh, start=1):
            ev = parse_line(line, line_no)
            if ev is not None:
                yield ev
