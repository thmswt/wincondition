"""Class/spec metadata accessors — backed by classes.json (the source of truth).

classes.json consolidates what used to be independently hardcoded in several
places (comp-letter codes, class colors, per-class cooldown kits, spec
inference signatures): this module is a thin, cached accessor layer over that
file, mirroring spells.py's role for spells.json. Postgres's `classes`/`specs`
tables (db/init/08_wow_classes.sql) are generated from the same file via
db/generate_wow_classes_sql.py, and the frontend's constant tables
(frontend/src/lib/wow_data.generated.ts) are generated from it via
tools/build_wow_data_ts.py — so there is exactly one place to add/curate a
class or spec.

Death Knight is included for color/letter parity with pre-existing frontend
data, but TBC has no Death Knight class - it carries no specs/cooldown kit/
signatures and never appears in `compOrder`.
"""

from __future__ import annotations

import json
from pathlib import Path

_DB_PATH = Path(__file__).resolve().parent.parent / "reference" / "classes.json"
_COMP_ORDER: list[str] | None = None
_CLASSES: dict[str, dict] | None = None  # class id -> record


def _load_db() -> dict[str, dict]:
    global _COMP_ORDER, _CLASSES
    if _CLASSES is None:
        _COMP_ORDER, _CLASSES = [], {}
        try:
            doc = json.loads(_DB_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        _COMP_ORDER = list(doc.get("compOrder") or [])
        for rec in doc.get("classes") or []:
            cid = rec.get("id")
            if cid:
                _CLASSES[cid] = rec
    return _CLASSES


def class_record(class_id: str | None) -> dict | None:
    """Full DB record ({id, name, compLetter, color, specs, cooldownKit,
    specCooldownKit, specSignatures}) for a class id, or None."""
    return _load_db().get(class_id) if class_id else None


def all_classes() -> list[dict]:
    """Every class record, DB order."""
    return list(_load_db().values())


def class_ids() -> set[str]:
    """The set of known class ids (replaces ad-hoc CLASS_NAMES-style sets)."""
    return set(_load_db().keys())


def comp_order() -> list[str]:
    """Class ordering used to build a stable comp key (DPS/utility before
    healer), matching the addon's matchup DB key convention."""
    _load_db()
    return _COMP_ORDER


def class_letter(class_id: str | None) -> str | None:
    rec = class_record(class_id)
    return rec.get("compLetter") if rec else None


def comp_key(classes: list[str]) -> str:
    """Class list -> stable comp letter code (e.g. ["WARLOCK","DRUID"] -> "LD").

    Public so other modules (analyzer.replay, the backend's comps knowledge
    base) can derive the same comp codes without duplicating class data.
    """
    order = comp_order()
    ordered = sorted(classes, key=lambda c: order.index(c) if c in order else 99)
    return "".join(class_letter(c) or "?" for c in ordered)


def cooldown_kit(class_id: str | None, spec_id: str | None = None) -> list[str]:
    """A class's expected cooldown kit: the baseline (every spec has it) plus,
    when `spec_id` is known, that spec's talent-locked additions. With no
    spec given, every spec's additions are unioned in (the old, spec-blind
    behavior) so callers without a resolved spec still degrade gracefully."""
    rec = class_record(class_id)
    if not rec:
        return []
    kit = list(rec.get("cooldownKit") or [])
    spec_kits = rec.get("specCooldownKit") or {}
    if spec_id:
        kit += spec_kits.get(spec_id) or []
    else:
        for extra in spec_kits.values():
            kit += extra
    return kit


def spec_record(class_id: str | None, spec_id: str | None) -> dict | None:
    rec = class_record(class_id)
    if not rec or not spec_id:
        return None
    return next((s for s in rec.get("specs") or [] if s.get("id") == spec_id), None)


def spec_signature(class_id: str | None, spell_name: str | None) -> str | None:
    """Spec a signature cast/aura implies for this class (a spec-locked
    talent ability essentially only that spec has), or None."""
    rec = class_record(class_id)
    if not rec or not spell_name:
        return None
    return (rec.get("specSignatures") or {}).get(spell_name.lower())
