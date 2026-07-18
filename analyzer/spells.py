"""Spell metadata accessors — backed by spells.json (the source of truth).

The deterministic engine needs a little *mechanics* knowledge per spell: is it
CC (and which DR group / school), an immunity, a tracked cooldown, an interrupt,
a purge, a noise aura, etc. All of that now lives in **spells.json** (built by
build_spell_db.py from Wowhead + curated classification). This module is a thin,
cached accessor layer over that file — there are deliberately *no* hardcoded
spell tables here anymore, so the JSON is the single place to add/curate spells.

Lookups are keyed by spell name (the combat log always gives us the name),
lower-cased; ids are available too. Unknown spells fall through as untyped, so
the pipeline never hard-depends on the DB being complete. Pure mechanics
constants that aren't per-spell (DR timing) stay here.
"""

from __future__ import annotations

import json
from pathlib import Path

# --- spell DB load ----------------------------------------------------------
_DB_PATH = Path(__file__).resolve().parent.parent / "reference" / "spells.json"
_DB_BY_NAME: dict[str, dict] | None = None
_DB_BY_ID: dict[int, dict] = {}


def _index(records: list[dict]) -> tuple[dict[str, dict], dict[int, dict]]:
    by_name: dict[str, dict] = {}
    by_id: dict[int, dict] = {}
    for r in records:
        name = (r.get("name") or "").lower()
        if name:
            by_name[name] = r
        if r.get("spellID") is not None:
            by_id[r["spellID"]] = r
    return by_name, by_id


def _load_db() -> dict[str, dict]:
    global _DB_BY_NAME, _DB_BY_ID
    if _DB_BY_NAME is None:
        try:
            records = json.loads(_DB_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            records = []
        _DB_BY_NAME, _DB_BY_ID = _index(records)
    return _DB_BY_NAME


def use_records(records: list[dict]) -> None:
    """Replace the cache with an explicit record set instead of spells.json.

    Lets a caller make Postgres the source of truth for this process without
    analyzer/ ever depending on a database: backend/app/spells_repo.py calls
    this (with rows read from the `spells` table) when
    ``WINCONDITION_STORAGE=postgres``, so the analysis pipeline sees the same
    live data the web app's API serves. The standalone `analyze.py` CLI never
    calls this, so reference/spells.json keeps working exactly as before.
    """
    global _DB_BY_NAME, _DB_BY_ID
    _DB_BY_NAME, _DB_BY_ID = _index(records)


def reload() -> None:
    """Force the next lookup to re-read spells.json from disk.

    File-mode cache invalidation only: the cache loads once and never expires
    on its own, so a same-process writer that just appended a new spell
    (analyzer/spell_store.py) calls this so later lookups see it immediately.
    Postgres-backed callers use `use_records()` instead - see
    backend/app/spells_repo.py's `sync_analyzer_cache()`.
    """
    global _DB_BY_NAME, _DB_BY_ID
    _DB_BY_NAME, _DB_BY_ID = None, {}


def spell(name: str | None) -> dict | None:
    """Full DB record for ``name`` (Wowhead facts + classification), or None."""
    return _load_db().get(name.lower()) if name else None


def spell_by_id(spell_id: int | None) -> dict | None:
    _load_db()
    return _DB_BY_ID.get(spell_id) if spell_id is not None else None


def all_spells() -> list[dict]:
    """Every named spell record (Wowhead facts + classification), DB order."""
    return list(_load_db().values())


def _flag(name: str | None, field: str) -> bool:
    rec = spell(name)
    return bool(rec and rec.get(field))


# --- class inference --------------------------------------------------------
def class_signature(spell_name: str | None) -> str | None:
    """Class a signature cast implies (a cast essentially only one class makes).

    The state engine majority-votes these across the match, so a stray
    pet/proc misattribution does not flip a player's class.
    """
    rec = spell(spell_name)
    if rec and rec.get("classSignature") and rec.get("class"):
        return rec["class"]
    return None


# --- crowd control ----------------------------------------------------------
# DR halves on the 2nd application and quarters on the 3rd within ~15-18s.
DR_RESET_SECONDS = 18.0
DR_LEVELS = {0: "full", 1: "half", 2: "quarter", 3: "immune"}


def cc_info(spell_name: str | None) -> dict | None:
    """``{"dr": <group>, "kind": <kind>}`` for a CC spell, else None."""
    rec = spell(spell_name)
    if rec and rec.get("cc"):
        return {"dr": rec.get("drCategory"), "kind": rec.get("ccKind")}
    return None


def cc_is_magic(spell_name: str | None) -> bool:
    """Whether a CC is magic-school (so blocked by Cloak, not by BoP).

    Read from the DB's ``ccSchool`` (derived from the Wowhead damage school with
    a physical-CC fallback at build time). Defaults to magic for unknown CC.
    """
    rec = spell(spell_name)
    if rec and rec.get("ccSchool"):
        return rec["ccSchool"] != "physical"
    return True


# --- immunities -------------------------------------------------------------
def immunity_scope(spell_name: str | None) -> str | None:
    """What an immunity aura blocks: ``"all" | "magic" | "physical"`` or None."""
    rec = spell(spell_name)
    return rec.get("immunityScope") if rec else None


def immunity_blocks(scope: str, cc_magic: bool) -> bool:
    """Does an immunity of ``scope`` nullify a CC of the given school?"""
    if scope == "all":
        return True
    if scope == "magic":
        return cc_magic
    if scope == "physical":
        return not cc_magic
    return False


# --- cooldowns --------------------------------------------------------------
def cooldown_info(spell_name: str | None) -> dict | None:
    """Category + cooldown seconds for a *tracked* cooldown, else None.

    ``cooldownCategory`` in the DB marks which spells we track as cooldowns (and
    their coaching category: offensive/defensive/cc/utility); the exact seconds
    come from the factual ``cooldown`` field (0 for off-GCD-only abilities).
    """
    rec = spell(spell_name)
    cat = rec.get("cooldownCategory") if rec else None
    if not cat:
        return None
    return {"category": cat, "cd": rec.get("cooldown") or 0}


def is_major_cooldown(spell_name: str | None) -> bool:
    """Notable, timeline-worthy cooldowns only: offensive CDs, or CD >= 45s.

    Keeps short/recurring abilities (Spell Lock 24s, Swiftmend 15s, Howl 40s,
    Shadow Ward 30s) out of the cooldown timeline while statistics still tally
    every cooldown use. Big defensives/CCs clear the bar.
    """
    info = cooldown_info(spell_name)
    if not info:
        return False
    return info["category"] == "offensive" or info["cd"] >= 45


def is_interrupt(spell_name: str | None) -> bool:
    return _flag(spell_name, "interrupt")


def is_burst(spell_name: str | None) -> bool:
    """Burst steroid: an offensive cooldown that defines a kill window."""
    return _flag(spell_name, "burst")


# --- trinkets (PvP trinket item procs only - NOT racials like Will of the
# Forsaken, which has its own independent cooldown; see reference/spells.json)
# A few well-known PvP-trinket ids that may not resolve to a named DB record.
TRINKET_SPELL_IDS = {42292, 5784}  # generic PvP trinket ids (varies)
# Every TBC PvP trinket shares this cooldown; used by mistakes.py to work out
# whether a trinket was actually available at a given moment.
TRINKET_COOLDOWN_SECONDS = 120.0


def is_trinket(spell_name: str | None, spell_id: int | None = None) -> bool:
    if spell_id in TRINKET_SPELL_IDS:
        return True
    return _flag(spell_name, "trinket") or bool(
        (rec := spell_by_id(spell_id)) and rec.get("trinket"))


# --- dispels / purges -------------------------------------------------------
def is_dispel(spell_name: str | None) -> bool:
    return _flag(spell_name, "dispel")


# --- aura classification (buff/debuff tracking) -----------------------------
def is_cooldown_buff(spell_name: str | None) -> bool:
    """A buff that represents a real cooldown - so purging it is notable."""
    return _flag(spell_name, "cooldownBuff")


def is_dispellable_buff(spell_name: str | None) -> bool:
    """True for buffs that count toward purge dilution: Magic-dispellable auras.

    Forms/tracking/stealth carry no dispel type, so they're naturally excluded
    (they can't be purged and don't reduce the odds a real cooldown buff goes).
    """
    rec = spell(spell_name)
    return bool(rec and rec.get("dispelType") == "Magic")


def is_noise_aura(spell_name: str | None) -> bool:
    """Arena-irrelevant auras (passives, procs, forms, tracking) to filter out."""
    return _flag(spell_name, "noise")


# --- totems -------------------------------------------------------------
# Each Shaman totem occupies one of four fixed elemental slots; dropping a
# new totem in the same slot silently destroys whichever totem was already
# there. This is a fixed TBC mechanic (not curated classification data, and
# not in spells.json) needed to track totem lifespans correctly: the combat
# log never logs a totem's death directly, only its (possibly early)
# replacement by the next same-slot summon.
TOTEM_SLOTS: dict[str, str] = {
    "Searing Totem": "fire", "Magma Totem": "fire", "Flametongue Totem": "fire",
    "Frost Resistance Totem": "fire",
    "Strength of Earth Totem": "earth", "Stoneskin Totem": "earth",
    "Stoneclaw Totem": "earth", "Earthbind Totem": "earth",
    "Tremor Totem": "earth", "Grounding Totem": "earth",
    "Mana Spring Totem": "water", "Healing Stream Totem": "water",
    "Mana Tide Totem": "water", "Poison Cleansing Totem": "water",
    "Disease Cleansing Totem": "water", "Fire Resistance Totem": "water",
    "Grace of Air Totem": "air", "Windfury Totem": "air",
    "Wrath of Air Totem": "air", "Sentry Totem": "air",
    "Nature Resistance Totem": "air", "Tranquil Air Totem": "air",
    "Windwall Totem": "air",
}


def totem_slot(spell_name: str | None) -> str | None:
    """Which of the four totem slots (fire/earth/water/air) a totem spell
    occupies, or None for a name we don't recognize as a totem."""
    return TOTEM_SLOTS.get(spell_name) if spell_name else None
