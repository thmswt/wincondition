"""Refresh reference/spells.json - the WinCondition spell database (the source
of truth).

spells.json holds two kinds of data per spell:

  * **Factual** (from Wowhead, analyzer/wowhead.py): name, class, cooldown, cast
    time, gcd, school, dispel type, mechanic, effects, flags, cost, range, ...
  * **Classification** (WinCondition's curated coaching knowledge): cc / DR group /
    cc school, immunity scope, cooldownCategory, dispel, trinket, interrupt,
    burst, cooldownBuff, noise, classSignature, category, important.

This script does NOT invent classification. spells.json *is* the authority for
it (hand-curated, version-controlled). A run simply:

  1. loads the existing spells.json and **preserves every classification field**,
  2. re-scrapes Wowhead and refreshes the factual fields,
  3. carries forward pipeline-only entries (no id) untouched,
  4. adds a blank-classification stub for any brand-new spell id (from the log
     or CURATED_IDS) so a human can curate it in the JSON afterwards.

Spell IDs are authoritative for the 2.5.5 client: read from the bundled combat
log (the names a TBC client emits), plus a curated map for arena spells absent
from the sample. Each curated id is verified by matching the scraped name back
to the spell key; a wrong guess is dropped (id -> null) with a warning.

Run (from the repo root):
      python tools/build_spell_db.py              # refresh facts, preserve classification
      python tools/build_spell_db.py --no-scrape  # rewrite from current JSON only (offline)

Wowhead responses cache under data/wowhead_cache/, so a rebuild is offline.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer import spell_build

LOG = ROOT / "logs" / "WoWCombatLog.txt"
UPLOAD_DIR = ROOT / "backend" / "uploads"
OUT = ROOT / "reference" / "spells.json"
OUT_META = ROOT / "reference" / "spell_metadata.json"

# Arena-relevant spells that don't appear in the bundled LD-mirror log. Best
# TBC max-rank ids; each is verified against the scraped name before we trust
# it (mismatches are reported and the id dropped). Extend this as new logs /
# comps are added.
CURATED_IDS: dict[str, int] = {
    "polymorph": 12826, "sap": 11297, "gouge": 1776, "blind": 2094,
    "hibernate": 18658, "frost nova": 27088, "cheap shot": 1833,
    "psychic scream": 10890, "seduction": 6358, "intimidating shout": 5246,
    "scatter shot": 19503, "counterspell": 2139, "shadowfury": 30414,
    "soulshatter": 29858, "cloak of shadows": 31224, "pain suppression": 33206,
    "nature's swiftness": 16188, "bloodlust": 2825, "heroism": 32182,
    "power infusion": 10060, "divine shield": 642, "divine protection": 498,
    "blessing of protection": 10278, "dispel magic": 988, "abolish poison": 2893,
    "cleanse": 4987, "purge": 8012, "will of the forsaken": 7744,
    "shield wall": 871, "icy veins": 12472, "arcane power": 12042,
    "rapid fire": 3045, "hammer of justice": 10308,
}

def _log_sources() -> list[Path]:
    """Every combat log worth mining for spell ids: the bundled sample plus
    every raw match log the backend has ever ingested (a much wider spread of
    classes/specs than the one sample match alone)."""
    sources = [LOG] if LOG.exists() else []
    if UPLOAD_DIR.is_dir():
        sources += sorted(UPLOAD_DIR.glob("*.txt"))
    return sources


# Subevents whose spellId names the spell actually being cast. Effect
# subevents (SPELL_ENERGIZE, SPELL_HEAL, ...) can legitimately carry a
# *different* id under the same display name (e.g. a talent/glyph proc id),
# so they're only trusted when a name never shows up on a cast event.
_CAST_AUTHORITATIVE = {"SPELL_CAST_SUCCESS", "SPELL_CAST_START"}


def log_spell_ids() -> dict[str, int]:
    """name (lower) -> id, mined from every combat log's SPELL_* prefixes.

    Across dozens of logs the same display name can carry more than one id
    (different ranks, or an effect line whose id diverges from its cast line -
    seen with e.g. "Life Tap"'s SPELL_ENERGIZE). Tally occurrences per
    (name, id) and, per name, prefer whichever id shows up on an actual cast
    event; only fall back to the plain majority vote for names that are never
    themselves cast (pure procs/effects/auras).
    """
    cast_counts: dict[str, Counter] = defaultdict(Counter)
    any_counts: dict[str, Counter] = defaultdict(Counter)
    for path in _log_sources():
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.split("  ", 1)
                if len(parts) < 2:
                    continue
                f = parts[1].rstrip("\n").split(",")
                sub = f[0]
                if sub.startswith(("SPELL_", "RANGE_")) or sub in ("DAMAGE_SHIELD",
                                                                   "DAMAGE_SPLIT"):
                    try:
                        name = f[10].strip('"').lower()
                        sid = int(f[9])
                    except (IndexError, ValueError):
                        continue
                    any_counts[name][sid] += 1
                    if sub in _CAST_AUTHORITATIVE:
                        cast_counts[name][sid] += 1
    ids: dict[str, int] = {}
    for name, counts in any_counts.items():
        source = cast_counts.get(name) or counts
        ids[name] = source.most_common(1)[0][0]
    return ids


def load_existing() -> dict[str, dict]:
    """lower(name) -> prior record from spells.json (the classification source)."""
    try:
        records = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {(r.get("name") or "").lower(): r for r in records if r.get("name")}


def build(scrape: bool = True) -> tuple[list[dict], list[str]]:
    log_ids = log_spell_ids()
    prior = load_existing()

    # entry key (lower name) -> {id, idSource}; union of log + prior + curated.
    entries: dict[str, dict] = {}
    for lc, sid in log_ids.items():
        entries[lc] = {"id": sid, "idSource": "log"}
    for lc, rec in prior.items():
        e = entries.setdefault(lc, {"id": None, "idSource": None})
        if e["id"] is None and rec.get("spellID") is not None:
            e["id"], e["idSource"] = rec["spellID"], "prior"
    for lc, sid in CURATED_IDS.items():
        e = entries.setdefault(lc, {"id": None, "idSource": None})
        if e["id"] is None:
            e["id"], e["idSource"] = sid, "curated"

    warnings: list[str] = []
    out: list[dict] = []
    for lc in sorted(entries):
        sid, src = entries[lc]["id"], entries[lc]["idSource"]
        prior_rec = prior.get(lc)
        record = spell_build.build_one(
            sid, lc, prior_rec=prior_rec, id_source=src, scrape=scrape,
            warn=warnings.append)
        if record is not None:
            out.append(record)
    out.sort(key=lambda r: r["name"].lower())
    return out, warnings


def build_metadata(records: list[dict]) -> list[dict]:
    """The WinCondition *coaching* metadata layer (see spell_metadata.md).

    A scaffold seeded with deterministic heuristic scores (0-10) derived from
    the DB flags, plus an ``aiMetadata`` slot left null for the future
    data-mined signals (killWindowWeight, "usually traded with trinket", ...).
    Only spells flagged ``important`` get an entry. Hand-tune scores here as the
    coaching model matures; this file is the single place to do it.
    """
    out = []
    for r in records:
        if not r["important"]:
            continue
        threat = 0
        if r["immunity"]:
            threat += 6
        if r["cc"]:
            threat += 5 if r["ccKind"] in ("stun", "fear", "silence") else 3
        if r["burst"]:
            threat += 5
        if r["interrupt"]:
            threat += 4
        burst = 8 if r["burst"] else (5 if r["offensive"] else 0)
        coach = min(10, threat // 2 + burst // 2
                    + (3 if r["cooldownBuff"] else 0)
                    + (2 if r["dispel"] or r["trinket"] else 0))
        out.append({
            "spellID": r["spellID"],
            "name": r["name"],
            "importance": min(5, 1 + (r["category"] in ("CC", "Defensive",
                              "Offensive", "Trinket")) + bool(r["immunity"])
                              + bool(r["burst"])),
            "category": r["category"],
            "burstScore": min(10, burst),
            "threatScore": min(10, threat),
            "coachScore": coach,
            "priority": 0,            # reserved: explicit coach ordering
            "aiMetadata": {           # future: data-mined from many matches
                "killWindowWeight": None,
                "oftenCausesDeaths": None,
                "usuallyTradedWithTrinket": None,
                "winrateImpact": None,
            },
        })
    out.sort(key=lambda m: (-m["coachScore"], -m["threatScore"], m["name"].lower()))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Refresh spells.json from Wowhead")
    ap.add_argument("--no-scrape", action="store_true",
                    help="rewrite from the current JSON only, no Wowhead fetch")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()

    records, warnings = build(scrape=not args.no_scrape)
    Path(args.out).write_text(
        json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    metadata = build_metadata(records)
    OUT_META.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    scraped = sum(1 for r in records if "wowhead" in r["sources"])
    withid = sum(1 for r in records if r["spellID"] is not None)
    print(f"Wrote {len(records)} spells to {args.out} "
          f"({withid} with spellID, {scraped} enriched from Wowhead).")
    print(f"Wrote {len(metadata)} coaching-metadata entries to {OUT_META}.")
    if warnings:
        print(f"\n{len(warnings)} warning(s):")
        for w in warnings:
            print("  -", w)


if __name__ == "__main__":
    main()
