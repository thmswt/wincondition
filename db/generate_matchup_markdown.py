"""Regenerate db/files/matchups/*.md from WinCondition/Matchups/Data/Matchups*.lua.

The addon's Lua files are still the curated authority for matchup guides (same
role Comps2v2.lua/Comps3v3.lua play for comps). This script turns each one into
a Markdown file with the same content shape `backend/app/brain.py` already
renders for a guide (`**Win condition:**`, `**Kill order:**`, ...), so the
Markdown becomes a reviewable, version-controlled intermediate: it - not the
Lua - is what `generate_matchups_sql.py` reads to seed the `kb_documents` table
for Postgres db-init (mirrors db/files/tier_lists/*.md's role for comps).

Run from the repo root:  python db/generate_matchup_markdown.py
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.app.db import seed_guides  # noqa: E402

_OUT_DIR = Path(__file__).resolve().parent / "files" / "matchups"


def _render(guide: dict) -> str:
    lines = [f"# {guide['friendlyComp']} vs {guide['enemyComp']}", ""]
    if guide["difficulty"]:
        lines += [f"**Difficulty:** {guide['difficulty']}", ""]
    if guide["winCondition"]:
        lines += [f"**Win condition:** {guide['winCondition']}", ""]
    if guide["killOrder"]:
        lines += [f"**Kill order:** {' → '.join(guide['killOrder'])}", ""]
    for key, label in (("dangers", "Dangers"), ("opener", "Opener"),
                       ("notes", "Notes")):
        if guide[key]:
            lines.append(f"**{label}:**")
            lines += [f"- {item}" for item in guide[key]]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    for bracket, fname in seed_guides._FILES.items():
        path = seed_guides._DATA_DIR / fname
        guides = seed_guides.parse_file(bracket, path)
        out_path = _OUT_DIR / f"{Path(fname).stem}.md"
        rendered = "\n---\n\n".join(_render(g) for g in guides)
        out_path.write_text(rendered, encoding="utf-8")
        print(f"{fname}: wrote {len(guides)} guides -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
