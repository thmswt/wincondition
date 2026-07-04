"""Arena Principles — the Brain's core TBC arena concepts (Phase 2).

Thin, cached Markdown reader over `db/files/principles/arena_principles.md`,
same "thin accessor" design as `classguides.py` / `comps.py`: the Markdown is
the hand-curated source of truth; this module only re-derives a structured
shape for the API + `db/generate_principles_sql.py`'s kb_documents seed.

The file is a single document: one `# N. Title` H1 per principle, separated
by `---` rules, with a leading (unnumbered) H1 doc title + intro paragraph
before the first rule.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from . import config

PRINCIPLES_PATH = (
    config.REPO_ROOT / "db" / "files" / "principles" / "arena_principles.md"
)

_BULLET_RE = re.compile(r"^[-*]\s+(.*)$")
_NUMBERED_TITLE_RE = re.compile(r"^(\d+)\.\s*(.+)$")


def _blocks(lines: list[str]) -> list[dict]:
    """Split a principle's body lines into bullet-list / prose blocks (wrapped
    prose lines fold back into one paragraph; bullets use "-" or "*")."""
    blocks: list[dict] = []
    i, n = 0, len(lines)
    while i < n:
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if _BULLET_RE.match(line):
            items = []
            while i < n and _BULLET_RE.match(lines[i].strip()):
                items.append(_BULLET_RE.match(lines[i].strip()).group(1).strip())
                i += 1
            blocks.append({"type": "bullets", "items": items})
            continue
        para = [line]
        i += 1
        while i < n and lines[i].strip() and not _BULLET_RE.match(lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        blocks.append({"type": "prose", "text": " ".join(para)})
    return blocks


def _parse(text: str) -> dict:
    # Split into chunks on "---" rule lines; each chunk holds one H1 section.
    chunks: list[list[str]] = [[]]
    for line in text.splitlines():
        if line.strip() == "---":
            chunks.append([])
        else:
            chunks[-1].append(line)

    title = None
    intro: list[dict] = []
    principles: list[dict] = []
    for idx, lines in enumerate(chunks):
        h1_idx = next((i for i, ln in enumerate(lines) if ln.startswith("# ")), None)
        if h1_idx is None:
            continue
        heading = lines[h1_idx][2:].strip()
        body_lines = lines[h1_idx + 1:]
        if idx == 0:
            title = heading
            intro = _blocks(body_lines)
            continue
        m = _NUMBERED_TITLE_RE.match(heading)
        number = int(m.group(1)) if m else len(principles) + 1
        name = m.group(2).strip() if m else heading
        principles.append(
            {
                "number": number,
                "title": name,
                "heading": heading,
                "blocks": _blocks(body_lines),
            }
        )
    return {"title": title or "Arena Principles", "intro": intro, "principles": principles}


@lru_cache(maxsize=1)
def _get_cached(path_str: str, mtime: float) -> dict:
    return _parse(Path(path_str).read_text(encoding="utf-8"))


def get_principles() -> dict:
    if not PRINCIPLES_PATH.is_file():
        return {"title": "Arena Principles", "intro": [], "principles": []}
    return _get_cached(str(PRINCIPLES_PATH), PRINCIPLES_PATH.stat().st_mtime)
