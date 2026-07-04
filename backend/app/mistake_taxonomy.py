"""Common Mistakes — the Brain's canonical TBC arena mistake taxonomy (Phase 2).

Thin, cached Markdown reader over `db/files/mistakes/mistakes.md`, same
"thin accessor" design as `principles.py`/`classguides.py`: the Markdown is
the hand-curated source of truth; this module only re-derives a structured
shape for the API + `db/generate_mistakes_sql.py`'s kb_documents seed.

Distinct from `analyzer/mistakes.py` (Stage 4 of the pipeline - the per-match
rule-based mistake *detector*): this module is the general reference
taxonomy of mistake *types* a coach should know about, not a detector, and
has no runtime dependency on it.

The file is a single document: an intro (what fields a detected mistake
should carry) then numbered `# N. Category` H1 sections, each holding one or
more `## Mistake Name` H2 entries with semi-structured fields (Description,
Examples, Principles, Severity, Indicators), all separated by `---` rules.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from . import config

MISTAKES_PATH = config.REPO_ROOT / "db" / "files" / "mistakes" / "mistakes.md"

_BULLET_RE = re.compile(r"^[-*]\s+(.*)$")
_NUMBERED_TITLE_RE = re.compile(r"^(\d+)\.\s*(.+)$")
_FIELD_LABELS = {"Description", "Examples", "Principles", "Severity", "Indicators"}


def _blocks(lines: list[str]) -> list[dict]:
    """Split lines into bullet-list / prose blocks (wrapped prose lines fold
    back into one paragraph; bullets use "-" or "*"). Used for the intro only
    - mistake entries have their own semi-structured field parser below."""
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


def _parse_mistake(category: str, category_number: int, lines: list[str]) -> dict | None:
    """Parse one `## Mistake Name` section's lines into a structured entry.

    Fields are "label lines" (a line that is exactly e.g. "Severity") followed
    by their content until the next label or the section ends - some fields
    are single-value (Description, Severity; lines are joined into one
    string), others are lists (Examples, Principles, Indicators; each line is
    an item, whether bulleted or not - "Principles" is sometimes a bare line
    with no bullet marker at all).
    """
    h2_idx = next((i for i, ln in enumerate(lines) if ln.startswith("## ")), None)
    if h2_idx is None:
        return None
    title = lines[h2_idx][3:].strip()

    sections: dict[str, list[str]] = {}
    label: str | None = None
    for raw in lines[h2_idx + 1:]:
        line = raw.strip()
        if not line:
            continue
        if line in _FIELD_LABELS:
            label = line
            sections.setdefault(label, [])
            continue
        if label is None:
            continue
        m = _BULLET_RE.match(line)
        sections[label].append(m.group(1).strip() if m else line)

    def text(name: str) -> str | None:
        parts = sections.get(name)
        return " ".join(parts) if parts else None

    return {
        "category": category,
        "categoryNumber": category_number,
        "title": title,
        "severity": text("Severity"),
        "description": text("Description"),
        "examples": sections.get("Examples", []),
        "principles": sections.get("Principles", []),
        "indicators": sections.get("Indicators", []),
    }


def _parse(text: str) -> dict:
    # Split into chunks on "---" rule lines, same technique as principles.py.
    chunks: list[list[str]] = [[]]
    for line in text.splitlines():
        if line.strip() == "---":
            chunks.append([])
        else:
            chunks[-1].append(line)

    title = None
    intro: list[dict] = []
    mistakes: list[dict] = []
    current_category = None
    current_category_number = 0

    for idx, lines in enumerate(chunks):
        if idx == 0:
            h1_idx = next((i for i, ln in enumerate(lines) if ln.startswith("# ")), None)
            if h1_idx is not None:
                title = lines[h1_idx][2:].strip()
                intro = _blocks(lines[h1_idx + 1:])
            continue

        # A chunk may open with a new "# N. Category" header before its
        # "## Mistake" - categories span many chunks (many mistakes per
        # category, one `---`-separated chunk per mistake), so the category
        # only updates when a chunk actually starts with one.
        h1_idx = next((i for i, ln in enumerate(lines) if ln.startswith("# ")), None)
        if h1_idx is not None:
            heading = lines[h1_idx][2:].strip()
            m = _NUMBERED_TITLE_RE.match(heading)
            current_category_number = int(m.group(1)) if m else current_category_number + 1
            current_category = m.group(2).strip() if m else heading

        entry = _parse_mistake(current_category, current_category_number, lines)
        if entry is not None:
            mistakes.append(entry)

    categories: dict[int, dict] = {}
    for entry in mistakes:
        cat = categories.setdefault(
            entry["categoryNumber"],
            {"number": entry["categoryNumber"], "name": entry["category"], "mistakes": []},
        )
        cat["mistakes"].append(entry)

    return {
        "title": title or "Common Mistakes",
        "intro": intro,
        "categories": sorted(categories.values(), key=lambda c: c["number"]),
    }


@lru_cache(maxsize=1)
def _get_cached(path_str: str, mtime: float) -> dict:
    return _parse(Path(path_str).read_text(encoding="utf-8"))


def get_mistakes() -> dict:
    if not MISTAKES_PATH.is_file():
        return {"title": "Common Mistakes", "intro": [], "categories": []}
    return _get_cached(str(MISTAKES_PATH), MISTAKES_PATH.stat().st_mtime)
