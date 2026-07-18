#!/usr/bin/env python3
"""
WinCondition - matchup coverage checker (standalone, NOT shipped with the addon).

Reports how complete the matchup database is across the 2v2 and 3v3 brackets.
It parses the Lua data files directly (no Lua runtime needed) and answers:

  * Which enemy comps have a generic "ANY_vs_<enemy>" baseline guide, and which
    are missing one (the biggest gaps - an enemy you have zero guidance against).
  * Coverage: how many specific "<friendly>_vs_<enemy>" guides exist, out of all
    possible ordered comp pairings. 100% means every comp pairing has its own
    specific guide (near-impossible, but it's the number to track). Baselines do
    NOT count toward coverage - they're a fallback, tracked separately.
  * Validation: matchup keys that reference a comp name not present in the comp
    registry (catches typos like RD_vs_LDD).

The goal is NOT a guide per comp pairing, but tracking completeness so the
important matchups can be prioritised.

Usage:
    python tools/check_matchup_coverage.py            # summary for both brackets
    python tools/check_matchup_coverage.py --bracket 2v2
    python tools/check_matchup_coverage.py --matrix    # full specific-guide grid
    python tools/check_matchup_coverage.py --missing-baselines   # gaps only

Exit code is non-zero if validation finds keys referencing unknown comps, so
this can be wired into CI later if desired.
"""

import argparse
import re
import sys
from pathlib import Path

# Repo layout: this file lives in <repo>/tools/, the addon data in
# <repo>/WinCondition/Matchups/Data/.
REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "WinCondition" / "Matchups" / "Data"

BRACKETS = ("2v2", "3v3")

# Matches a top-level table key written as `["Name"] =` (comp names and matchup
# keys both use this form; inner guide fields use bare identifiers so they don't
# match).
KEY_RE = re.compile(r'^\s*\["([^"]+)"\]\s*=')

ANY = "ANY"


def parse_keys(path):
    """Return the list of `["..."]` table keys in a Lua data file, in order."""
    if not path.is_file():
        sys.exit(f"error: expected data file not found: {path}")
    keys = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = KEY_RE.match(line)
        if m:
            keys.append(m.group(1))
    return keys


def load_bracket(bracket):
    """Load comp names and matchup data for a bracket.

    Returns (comps, baselines, specifics, unknown_refs):
      comps        - set of comp names
      baselines    - set of enemy comp names that have an ANY_vs_<enemy> guide
      specifics    - set of (friendly, enemy) tuples with a specific guide
      unknown_refs - list of (key, [unknown comp names]) for validation
    """
    comps = set(parse_keys(DATA_DIR / f"Comps{bracket}.lua"))
    matchup_keys = parse_keys(DATA_DIR / f"Matchups{bracket}.lua")

    baselines = set()
    specifics = set()
    unknown_refs = []

    for key in matchup_keys:
        if "_vs_" not in key:
            unknown_refs.append((key, ["<malformed key: no '_vs_'>"]))
            continue
        friendly, enemy = key.split("_vs_", 1)

        # Validate referenced comp names (ANY is the wildcard, not a comp).
        bad = [c for c in (friendly, enemy) if c != ANY and c not in comps]
        if bad:
            unknown_refs.append((key, bad))

        if friendly == ANY:
            baselines.add(enemy)
        else:
            specifics.add((friendly, enemy))

    return comps, baselines, specifics, unknown_refs


def report_bracket(bracket, show_matrix, missing_only):
    comps, baselines, specifics, unknown_refs = load_bracket(bracket)
    names = sorted(comps)
    n = len(names)
    total_pairs = n * n  # ordered pairings, mirrors included

    missing_baselines = sorted(c for c in names if c not in baselines)

    print(f"=== {bracket} ===")
    print(f"  comps:              {n}")
    print(f"  possible pairings:  {total_pairs}  (ordered, mirrors included)")
    print(f"  coverage:           {len(specifics)}/{total_pairs} pairings "
          f"({pct(len(specifics), total_pairs)})  [specific guides only]")
    print(f"  baseline guides:    {len(baselines)}/{n} enemy comps "
          f"({pct(len(baselines), n)})  [ANY_vs_<enemy> fallback, not counted as coverage]")

    if missing_baselines:
        print(f"  MISSING BASELINES ({len(missing_baselines)}) - "
              f"no ANY_vs_<enemy> guide, zero guidance vs these enemies:")
        for c in missing_baselines:
            print(f"      - {c}")
    else:
        print("  every enemy comp has a baseline guide.")

    if not missing_only:
        if specifics:
            print(f"  specific guides ({len(specifics)}):")
            for f, e in sorted(specifics):
                print(f"      - {f}_vs_{e}")

    if unknown_refs:
        print(f"  !! VALIDATION: {len(unknown_refs)} matchup key(s) reference "
              f"unknown comps:")
        for key, bad in unknown_refs:
            print(f"      - {key}  ->  {', '.join(bad)}")

    if show_matrix:
        print_matrix(names, baselines, specifics)

    print()
    return unknown_refs


def print_matrix(names, baselines, specifics):
    """Rows = friendly, cols = enemy. S=specific, b=baseline only, .=uncovered."""
    width = max((len(x) for x in names), default=4)
    print("  specific-guide matrix (rows=friendly, cols=enemy):")
    print("    legend: S = specific guide, b = baseline only, . = uncovered")
    header = " " * (width + 2) + " ".join(short(e) for e in names)
    print("    " + header)
    for f in names:
        cells = []
        for e in names:
            if (f, e) in specifics:
                cells.append("S")
            elif e in baselines:
                cells.append("b")
            else:
                cells.append(".")
        print(f"    {f.ljust(width)}  " + " ".join(c.center(2) for c in cells))


def short(name):
    """Two-char column header for the matrix."""
    return name[:2].center(2)


def pct(part, whole):
    return f"{(100.0 * part / whole):.0f}%" if whole else "n/a"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bracket", choices=BRACKETS,
                    help="only check this bracket (default: both)")
    ap.add_argument("--matrix", action="store_true",
                    help="print the full friendly-vs-enemy coverage grid")
    ap.add_argument("--missing-baselines", action="store_true",
                    help="show only the gaps, not the list of existing guides")
    args = ap.parse_args()

    brackets = [args.bracket] if args.bracket else list(BRACKETS)

    print(f"WinCondition matchup coverage  (data: {DATA_DIR})\n")
    had_errors = False
    for b in brackets:
        unknown_refs = report_bracket(b, args.matrix, args.missing_baselines)
        had_errors = had_errors or bool(unknown_refs)

    sys.exit(1 if had_errors else 0)


if __name__ == "__main__":
    main()
