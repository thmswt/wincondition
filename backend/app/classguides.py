"""Class & Talent Guides — the Brain's per-spec PvP guides.

Curated Markdown is the source of truth, same design as `comps.py`'s tier
lists and `spells.json`: this module is a thin, cached reader over
`db/files/guides/*.md` (+ the linked `db/files/tier_lists/*.md`), no
per-class content hardcoded in Python.

Filename convention: `db/files/guides/{Spec}_{Class}_PvP_Guide_TBC.md`, e.g.
`Restoration_Druid_PvP_Guide_TBC.md`. Each guide file follows a fixed section
layout (see any existing guide): an H1 title, a blockquote source note, then
`## Meta Position`, `## Strengths`, `## Weaknesses`, `## Core Abilities`,
`## Stat Priority`, `## Race Choice`, `## Best Arena Compositions` (a link to
the matching tier-list file) and a trailing `## Further Reading ...` note.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from . import config

GUIDES_DIR = config.REPO_ROOT / "db" / "files" / "guides"

_FILENAME_RE = re.compile(r"^([A-Za-z]+)_([A-Za-z]+)_PvP_Guide_TBC\.md$")
_BULLET_RE = re.compile(r"^-\s+(.*)$")
_BOLD_LEAD_RE = re.compile(r"^\*\*(.+?)\*\*\s*(?:[—-]\s*)?(.*)$")
_LABEL_VALUE_RE = re.compile(r"^\*\*(.+?):\*\*\s*(.*)$")
_CATEGORY_HEADER_RE = re.compile(r"^\*\*(.+?)\*\*$")
_MD_LINK_RE = re.compile(r"\(([^)]+\.md)\)")
_URL_RE = re.compile(r"https?://[^\s)]+")


class GuideNotFound(Exception):
    """Raised when no guide exists for the requested class/spec."""


def _iter_guide_files():
    if not GUIDES_DIR.is_dir():
        return
    for path in sorted(GUIDES_DIR.glob("*_PvP_Guide_TBC.md")):
        m = _FILENAME_RE.match(path.name)
        if m:
            yield m.group(2).upper(), m.group(1), path  # (CLASS, Spec, path)


def _first_h1(path: Path) -> str | None:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return None


def list_classes() -> list[dict]:
    """[{class, specs: [{spec, title}]}] grouped by class, for a class-then-spec picker."""
    by_class: dict[str, list[dict]] = {}
    for cls, spec, path in _iter_guide_files():
        by_class.setdefault(cls, []).append(
            {"spec": spec, "title": _first_h1(path) or f"{spec} {cls.title()}"}
        )
    return [
        {"class": cls, "specs": sorted(specs, key=lambda s: s["spec"])}
        for cls, specs in sorted(by_class.items())
    ]


def _find_path(cls: str, spec: str) -> tuple[str, str, Path]:
    """Case-insensitive lookup; returns the canonical (CLASS, Spec, path)."""
    want_cls, want_spec = cls.strip().lower(), spec.strip().lower()
    for found_cls, found_spec, path in _iter_guide_files():
        if found_cls.lower() == want_cls and found_spec.lower() == want_spec:
            return found_cls, found_spec, path
    raise GuideNotFound(f"{spec} {cls}")


def guide_path(cls: str, spec: str) -> Path:
    """The backing Markdown file for a class/spec guide (used by the
    db/generate_classguides_sql.py seed script to embed the raw file text)."""
    return _find_path(cls, spec)[2]


# ===========================================================================
# Markdown -> blocks
# ===========================================================================

def _blocks(lines: list[str]) -> list[dict]:
    """Split a section's raw lines into typed blocks: bullet lists, fenced code,
    a bold-only "heading" line (Core Abilities subcategories), or prose
    paragraphs (wrapped lines joined back into one string)."""
    blocks: list[dict] = []
    i, n = 0, len(lines)
    while i < n:
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if line.startswith("```"):
            i += 1
            code: list[str] = []
            while i < n and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1  # skip closing fence
            blocks.append({"type": "code", "text": "\n".join(code).strip()})
            continue
        if _BULLET_RE.match(line):
            # Markdown soft-wraps long bullets onto indented continuation
            # lines; fold those back into the same item until a blank line,
            # the next "- " bullet, or the section ends.
            items: list[str] = []
            current: str | None = None
            while i < n and lines[i].strip():
                stripped = lines[i].strip()
                bm = _BULLET_RE.match(stripped)
                if bm:
                    if current is not None:
                        items.append(current)
                    current = bm.group(1).strip()
                elif current is not None:
                    current += " " + stripped
                else:
                    break
                i += 1
            if current is not None:
                items.append(current)
            blocks.append({"type": "bullets", "items": items})
            continue
        if _CATEGORY_HEADER_RE.match(line):
            blocks.append(
                {"type": "heading", "text": _CATEGORY_HEADER_RE.match(line).group(1)}
            )
            i += 1
            continue
        para = [line]
        i += 1
        while (
            i < n
            and lines[i].strip()
            and not _BULLET_RE.match(lines[i].strip())
            and not lines[i].strip().startswith("```")
            and not _CATEGORY_HEADER_RE.match(lines[i].strip())
        ):
            para.append(lines[i].strip())
            i += 1
        blocks.append({"type": "prose", "text": " ".join(para)})
    return blocks


def _bullet_item(text: str) -> dict:
    m = _BOLD_LEAD_RE.match(text)
    if m:
        return {"lead": m.group(1).strip().rstrip(":").strip(), "detail": m.group(2).strip()}
    return {"lead": None, "detail": text}


def _facts_section(blocks: list[dict]) -> dict:
    facts: list[dict] = []
    summary_parts: list[str] = []
    for b in blocks:
        if b["type"] == "bullets":
            for item in b["items"]:
                m = _LABEL_VALUE_RE.match(item)
                if m:
                    facts.append({"label": m.group(1).strip(), "value": m.group(2).strip()})
        elif b["type"] == "prose":
            summary_parts.append(b["text"])
    return {"facts": facts, "summary": " ".join(summary_parts)}


def _bullet_section(blocks: list[dict]) -> list[dict]:
    out = []
    for b in blocks:
        if b["type"] == "bullets":
            out.extend(_bullet_item(item) for item in b["items"])
    return out


def _abilities_section(blocks: list[dict]) -> list[dict]:
    groups = []
    category = None
    for b in blocks:
        if b["type"] == "heading":
            category = b["text"]
        elif b["type"] == "bullets" and category:
            groups.append({"category": category, "abilities": b["items"]})
            category = None
    return groups


def _stat_priority_section(blocks: list[dict]) -> dict:
    priority = ""
    notes: list[dict] = []
    for b in blocks:
        if b["type"] == "code" and not priority:
            priority = b["text"]
        elif b["type"] == "bullets":
            notes.extend(_bullet_item(item) for item in b["items"])
    return {"priority": priority, "notes": notes}


def _parse_tier_list(text: str) -> list[dict]:
    """`# {bracket}` / `## {tier}` nested comp list -> [{bracket, tiers:
    [{tier, comps}]}], mirroring db/files/tier_lists' class-spec format."""
    brackets: list[dict] = []
    bracket = None
    tier = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## "):
            tier = {"tier": line[3:].strip(), "comps": []}
            if bracket is not None:
                bracket["tiers"].append(tier)
            continue
        if line.startswith("#"):
            bracket = {"bracket": line.lstrip("#").strip(), "tiers": []}
            brackets.append(bracket)
            tier = None
            continue
        if tier is not None:
            tier["comps"].append(line)
    return brackets


def _comps_section(blocks: list[dict], guide_path: Path) -> list[dict]:
    joined = " ".join(b["text"] for b in blocks if b["type"] == "prose")
    m = _MD_LINK_RE.search(joined)
    if not m:
        return []
    tier_path = (guide_path.parent / m.group(1)).resolve()
    if not tier_path.is_file():
        return []
    return _parse_tier_list(tier_path.read_text(encoding="utf-8"))


def _further_reading_section(heading: str, blocks: list[dict]) -> dict:
    text = " ".join(b["text"] for b in blocks if b["type"] == "prose")
    return {"heading": heading, "text": text}


# ===========================================================================
# Whole-document parse
# ===========================================================================

def _parse_guide(text: str, path: Path) -> dict:
    title = None
    source_lines: list[str] = []
    sections: dict[str, list[str]] = {}
    heading = None
    body: list[str] = []
    seen_title = False
    for line in text.splitlines():
        if line.startswith("## "):
            if heading is not None:
                sections[heading] = body
            heading = line[3:].strip()
            body = []
            continue
        if not seen_title and line.startswith("# "):
            title = line[2:].strip()
            seen_title = True
            continue
        if heading is None:
            if line.strip().startswith(">"):
                source_lines.append(line.strip().lstrip(">").strip())
            continue
        body.append(line)
    if heading is not None:
        sections[heading] = body

    source_note = " ".join(s for s in source_lines if s)
    url_match = _URL_RE.search(source_note)

    stat_section = next((v for k, v in sections.items() if k == "Stat Priority"), [])
    comps_section = next(
        (v for k, v in sections.items() if k == "Best Arena Compositions"), []
    )
    further_heading = next(
        (k for k in sections if k.startswith("Further Reading")), ""
    )

    return {
        "title": title or path.stem,
        "sourceUrl": url_match.group(0) if url_match else None,
        "sourceNote": source_note,
        "metaPosition": _facts_section(_blocks(sections.get("Meta Position", []))),
        "strengths": _bullet_section(_blocks(sections.get("Strengths", []))),
        "weaknesses": _bullet_section(_blocks(sections.get("Weaknesses", []))),
        "abilities": _abilities_section(_blocks(sections.get("Core Abilities", []))),
        "statPriority": _stat_priority_section(_blocks(stat_section)),
        "raceChoice": _bullet_section(_blocks(sections.get("Race Choice", []))),
        "tierList": _comps_section(_blocks(comps_section), path),
        "furtherReading": _further_reading_section(
            further_heading, _blocks(sections.get(further_heading, []))
        ),
    }


@lru_cache(maxsize=32)
def _get_cached(path_str: str, mtime: float) -> dict:
    return _parse_guide(Path(path_str).read_text(encoding="utf-8"), Path(path_str))


def get_guide(cls: str, spec: str) -> dict:
    found_cls, found_spec, path = _find_path(cls, spec)
    parsed = _get_cached(str(path), path.stat().st_mtime)
    return {"class": found_cls, "spec": found_spec, **parsed}
