"""Seed the Brain with the addon's curated matchup guides.

Parses `WinCondition/Matchups/Data/Matchups{2v2,3v3}.lua` and upserts each entry as
a matchup guide (idempotent by bracket + friendly + enemy comp), so the existing
hand-written strategy DB pre-populates the editable knowledge base.

    python -m backend.app.db.seed_guides            # both brackets
    python -m backend.app.db.seed_guides --dry-run  # parse + print, no writes

Respects WINCONDITION_STORAGE (writes to Postgres or the file store accordingly).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from .. import brain, config

_DATA_DIR = config.REPO_ROOT / "WinCondition" / "Matchups" / "Data"
_FILES = {"2v2": "Matchups2v2.lua", "3v3": "Matchups3v3.lua"}

_BRACKET_RE = re.compile(r'RegisterMatchups\("(\d+v\d+)"')
_ENTRY_RE = re.compile(r'\["([^"]+)"\]\s*=\s*\{(.*?)\n    \},', re.DOTALL)
_SCALAR_RE = re.compile(r'(\w+)\s*=\s*"((?:[^"\\]|\\.)*)"')
_LIST_RE = re.compile(r'(\w+)\s*=\s*\{([^}]*)\}', re.DOTALL)
_QUOTED_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')


def _parse_block(body: str) -> tuple[dict, dict]:
    """Return (scalars, lists) parsed from one entry body."""
    lists = {name: _QUOTED_RE.findall(items)
             for name, items in _LIST_RE.findall(body)}
    # scalars: skip names already captured as lists (their inner strings match too)
    scalars = {name: val for name, val in _SCALAR_RE.findall(body)
               if name not in lists}
    return scalars, lists


def parse_file(bracket: str, path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    m = _BRACKET_RE.search(text)
    if m:
        bracket = m.group(1)
    guides = []
    for key, body in _ENTRY_RE.findall(text):
        friendly, _, enemy = key.partition("_vs_")
        scalars, lists = _parse_block(body)
        guides.append({
            "bracket": bracket,
            "friendlyComp": friendly,
            "enemyComp": enemy or key,
            "title": f"{friendly} vs {enemy}" if enemy else key,
            "difficulty": scalars.get("difficulty", ""),
            "winCondition": scalars.get("winCondition", ""),
            "killOrder": lists.get("kill_order", []),
            "dangers": lists.get("dangers", []),
            "opener": lists.get("opener", []),
            "notes": lists.get("notes", []),
        })
    return guides


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Seed matchup guides from the addon.")
    ap.add_argument("--dry-run", action="store_true",
                    help="parse and print, don't write")
    args = ap.parse_args(argv)

    total = 0
    for bracket, fname in _FILES.items():
        path = _DATA_DIR / fname
        if not path.is_file():
            print(f"skip: {path} not found", file=sys.stderr)
            continue
        guides = parse_file(bracket, path)
        print(f"{fname}: parsed {len(guides)} guides")
        for g in guides:
            if args.dry_run:
                print(f"  [{g['bracket']}] {g['title']:18} ({g['difficulty']}) "
                      f"kill={len(g['killOrder'])} danger={len(g['dangers'])} "
                      f"opener={len(g['opener'])} notes={len(g['notes'])}")
            else:
                brain.upsert_by_key(g)
        total += len(guides)

    print(f"{'parsed' if args.dry_run else 'seeded'} {total} guides total")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
