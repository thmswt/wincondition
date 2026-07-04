"""Build one spells.json-shaped record from a spell id - the reusable core
`build_spell_db.py` and the live auto-import path (`backend/app/spell_import.py`)
both call, so there is exactly one implementation of "scrape Wowhead, validate,
merge with classification" rather than two copies that can drift.

`build_spell_db.py` still owns everything about *which* ids exist to rebuild
(log mining, `CURATED_IDS`, the full spells.json rewrite); this module only
knows how to turn a single `(spell_id, name)` into one record.
"""

from __future__ import annotations

import re
from typing import Callable, Optional

from . import wowhead

# Curated classification fields - carried forward verbatim from a prior record.
# "curated" itself is one of these: it travels with the record like any other
# classification field, so a human/LLM review, once marked, survives rebuilds.
CLASSIFICATION_FIELDS = (
    "category", "important", "interrupt", "cc", "ccKind", "ccSchool",
    "drCategory", "cooldownCategory", "offensive", "defensive", "burst",
    "immunity", "immunityScope", "dispel", "trinket", "cooldownBuff", "noise",
    "classSignature", "curated",
)

# Factual fields - refreshed from Wowhead when an id is available.
FACT_FIELDS = (
    "cooldown", "castTime", "gcd", "gcdCategory", "duration", "school",
    "dispelType", "mechanic", "cost", "range", "maxTargets", "auraProcChance",
    "effects", "flags", "icon", "description",
)

# A brand-new spell with no prior classification gets these neutral defaults.
# curated=False is the whole point: it's the one field that flags "nobody has
# reviewed this yet" - see backend/app/spells_repo.py's uncurated_records().
STUB_CLASSIFICATION = {
    "category": "Utility", "important": False, "interrupt": False, "cc": False,
    "ccKind": None, "ccSchool": None, "drCategory": None,
    "cooldownCategory": None, "offensive": False, "defensive": False,
    "burst": False, "immunity": False, "immunityScope": None, "dispel": False,
    "trinket": False, "cooldownBuff": False, "noise": False,
    "classSignature": False, "curated": False,
}

FIELD_ORDER = (
    "spellID", "name", "class", "spec", "category", "cooldown", "castTime",
    "gcd", "gcdCategory", "duration", "school", "dispelType", "mechanic",
    "cost", "range", "maxTargets", "auraProcChance", "effects", "flags", "icon",
    "important", "interrupt", "cc", "ccKind", "ccSchool", "drCategory",
    "cooldownCategory", "offensive", "defensive", "burst", "immunity",
    "immunityScope", "dispel", "trinket", "cooldownBuff", "noise",
    "classSignature", "curated", "description", "sources",
)


def title_case(name: str) -> str:
    """Title-case a lower-cased spell key without botching apostrophes."""
    return re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize(), name)


def norm_name(name: Optional[str]) -> str:
    if not name:
        return ""
    n = name.lower().strip()
    n = re.sub(r"\s+effect$", "", n)        # "Freezing Trap Effect" -> "..."
    return n


def merge_fact(field: str, facts: dict, prior_rec: Optional[dict]):
    """Scraped value, falling back to the prior JSON value when the scrape is
    missing it (so a Wowhead gap never erases known factual data)."""
    val = facts.get(field) if facts else None
    return val if val is not None else (prior_rec or {}).get(field)


def ordered(record: dict) -> dict:
    return {k: record[k] for k in FIELD_ORDER if k in record}


def _default_warn(msg: str) -> None:
    pass


def build_one(
    spell_id: Optional[int],
    lc: str,
    *,
    prior_rec: Optional[dict],
    id_source: Optional[str],
    scrape: bool = True,
    warn: Callable[[str], None] = _default_warn,
) -> Optional[dict]:
    """Build one record for spell key ``lc`` (lower-cased display name).

    ``id_source`` is one of "log" / "prior" / "curated" / None: only a
    "curated" id gets re-validated against the scraped name (a hand-guessed id
    can be wrong; a log-sourced id is the client's own ground truth and is
    trusted as-is). Returns None when there's nothing to emit (a curated id
    was dropped and there's no prior record to fall back to).
    """
    sid = spell_id
    facts: dict = {}
    if scrape and sid is not None:
        try:
            scraped = wowhead.scrape(sid)
        except Exception as exc:                       # noqa: BLE001
            warn(f"scrape failed for {lc} (id {sid}): {exc}")
            scraped = None
        if scraped and scraped.get("name"):
            if id_source == "curated" and norm_name(scraped["name"]) != norm_name(lc):
                warn(
                    f"curated id {sid} resolved to '{scraped['name']}' "
                    f"!= '{lc}' - dropping id")
                sid = None
            else:
                facts = scraped
        elif scraped:
            warn(f"id {sid} ({lc}) did not resolve to a spell")
            if id_source == "curated":
                sid = None

    if prior_rec is None and not facts:
        return None  # nothing to emit (curated id was dropped, no prior data)

    name = (facts.get("name") or (prior_rec or {}).get("name") or title_case(lc))
    cls = {f: (prior_rec or STUB_CLASSIFICATION).get(
               f, STUB_CLASSIFICATION[f]) for f in CLASSIFICATION_FIELDS}
    if prior_rec is None:
        warn(f"new spell '{name}' (id {sid}) - stub classification")

    record = {
        "spellID": sid,
        "name": name,
        "class": ((prior_rec or {}).get("class") or facts.get("class")),
        "spec": (prior_rec or {}).get("spec", "Any"),
        "category": cls["category"],
        # Facts come from the scrape; fall back to the prior value when the
        # scrape lacks one (pet/ability pages omit some cooldowns) so a
        # scrape gap never wipes known data.
        **{f: merge_fact(f, facts, prior_rec)
           for f in FACT_FIELDS if f != "description"},
        **{k: cls[k] for k in CLASSIFICATION_FIELDS if k != "category"},
        "description": merge_fact("description", facts, prior_rec),
        "sources": (["wowhead"] if facts else []) + ["pipeline"],
    }
    # Keep the original field order of spells.json for clean diffs.
    return ordered(record)
