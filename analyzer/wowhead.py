"""Wowhead scraper - the source of *factual* spell data for the spell DB.

Wowhead has no public API, so we read the TBC Classic tooltip endpoint
(``nether.wowhead.com/tbc/tooltip/spell/<id>``) which returns a small JSON blob
with the rendered tooltip HTML. That HTML is far cheaper to parse than the full
spell page and carries everything we need: name, required class, cooldown, cast
time, resource cost, range, dispel type and the description text.

Responses are cached on disk (``data/wowhead_cache/<id>.json``) so a rebuild is
offline and we never hammer Wowhead. Delete the cache dir to force a refresh.

This module is *only* factual mechanics from Wowhead. It is merged with the
pipeline's curated classification (analyzer/spells.py) in build_spell_db.py;
keeping the two apart means a Wowhead format change can't corrupt detection.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from html import unescape
from pathlib import Path
from typing import Optional

TOOLTIP_URL = "https://nether.wowhead.com/tbc/tooltip/spell/{id}"
PAGE_URL = "https://www.wowhead.com/tbc/spell={id}"
CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "wowhead_cache"
_UA = {"User-Agent": "Mozilla/5.0 (WinCondition spell-db builder)"}

_CLASSES = ("Warrior", "Paladin", "Hunter", "Rogue", "Priest",
            "Shaman", "Mage", "Warlock", "Druid", "Death Knight")

# Wowhead soft-blocks (403/429) after a burst of requests and clears again
# after a short cooldown, seen empirically during a big rebuild; back off and
# retry a few times rather than dropping the spell's facts entirely.
_RETRY_BACKOFF = (5, 15, 40)


def _get(url: str) -> bytes:
    last: Optional[urllib.error.HTTPError] = None
    for attempt, backoff in enumerate((0, *_RETRY_BACKOFF)):
        if backoff:
            time.sleep(backoff)
        try:
            req = urllib.request.Request(url, headers=_UA)
            return urllib.request.urlopen(req, timeout=30).read()
        except urllib.error.HTTPError as exc:
            if exc.code not in (403, 429):
                raise
            last = exc
    raise last


def _fetch_raw(spell_id: int, *, throttle: float = 0.4) -> dict:
    """Return the parsed tooltip JSON for ``spell_id``, using the disk cache."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = CACHE_DIR / f"{spell_id}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    raw = _get(TOOLTIP_URL.format(id=spell_id)).decode("utf-8", "replace")
    data = json.loads(raw)
    cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    time.sleep(throttle)  # be polite to Wowhead between live fetches
    return data


def _fetch_page(spell_id: int, *, throttle: float = 0.4) -> str:
    """Return the full spell page HTML for ``spell_id`` (cached on disk).

    The ``#spelldetails`` table on this page carries fields the tooltip endpoint
    omits: damage School, GCD, Mechanic, Effects, Flags, etc.
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = CACHE_DIR / f"{spell_id}.html"
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    html = _get(PAGE_URL.format(id=spell_id)).decode("utf-8", "replace")
    cache.write_text(html, encoding="utf-8")
    time.sleep(throttle)
    return html


def _clean_cell(frag: str) -> Optional[str]:
    s = re.sub(r"(?i)<br\s*/?>", " | ", frag)
    s = re.sub(r"<[^>]+>", "", s)
    s = unescape(s).replace("\xa0", " ")
    s = re.sub(r"\s*\|\s*", " | ", s)
    s = re.sub(r"[ \t\n]+", " ", s).strip(" |").strip()
    return s or None


def _seconds(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    m = re.search(r"([\d.]+)\s*(sec|min|hr)", text)
    if not m:
        return None
    return float(m.group(1)) * {"sec": 1, "min": 60, "hr": 3600}[m.group(2)]


def parse_details(html: str) -> dict:
    """Parse the ``#spelldetails`` table into the extra mechanics fields."""
    start = html.find('id="spelldetails"')
    if start == -1:
        return {}
    flags = html.find("Flags", start)
    end = html.find("</table>", flags if flags != -1 else start)
    block = html[start:end if end != -1 else start + 6000]

    fields: dict[str, str] = {}
    effects: list[str] = []
    flag_list: list[str] = []
    for m in re.finditer(r"<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>", block, re.S):
        label = _clean_cell(m.group(1))
        raw = m.group(2)
        if not label:
            continue
        if label == "Flags":
            flag_list = [c for li in re.findall(r"<li[^>]*>(.*?)</li>", raw, re.S)
                         if (c := _clean_cell(li))]
            continue
        if re.fullmatch(r"Effect(?: #\d+)?", label):
            val = _clean_cell(raw)
            if val:
                effects.append(val)
            continue
        fields[label] = _clean_cell(raw)

    def na(v: Optional[str]) -> Optional[str]:
        return None if v and v.lower() == "n/a" else v

    return {
        "school": na(fields.get("School")),
        "mechanic": na(fields.get("Mechanic")),
        "gcd": _seconds(fields.get("GCD")),
        "gcdCategory": na(fields.get("GCD category")),
        "auraProcChance": na(fields.get("Aura proc chance")),
        "maxTargets": na(fields.get("Max targets")),
        "effects": effects or None,
        "flags": flag_list or None,
    }


def _parse_cooldown(tooltip: str) -> Optional[float]:
    # Wowhead emits e.g. "<!--baseCooldown:6 min cooldown-->" or a plain
    # "30 sec cooldown" in the tooltip body.
    m = re.search(r"baseCooldown:([^<]+?cooldown)", tooltip)
    text = m.group(1) if m else None
    if not text:
        m = re.search(r"([\d.]+\s*(?:sec|min|hr)\s*cooldown)", tooltip)
        text = m.group(1) if m else None
    if not text:
        return None
    val = re.search(r"([\d.]+)\s*(sec|min|hr)", text)
    if not val:
        return None
    n, unit = float(val.group(1)), val.group(2)
    return n * {"sec": 1, "min": 60, "hr": 3600}[unit]


def _parse_cast_time(tooltip: str) -> Optional[float]:
    if re.search(r">\s*Instant", tooltip) or "Instant cast" in tooltip:
        return 0.0
    m = re.search(r"([\d.]+)\s*sec cast", tooltip)
    return float(m.group(1)) if m else None


def _parse_range(tooltip: str) -> Optional[int]:
    if "Melee Range" in tooltip:
        return 5
    m = re.search(r"(\d+)\s*yd range", tooltip)
    return int(m.group(1)) if m else None


def _parse_cost(tooltip: str) -> Optional[str]:
    m = re.search(r">([^<>]*(?:base mana|Mana|Energy|Rage|Runic|Health)[^<>]*)<",
                  tooltip)
    return unescape(m.group(1).strip()) if m else None


def _parse_duration(tooltip: str) -> Optional[int]:
    for pat in (r"for up to (\d+)\s*sec", r"[Ll]asts?(?: up to)? (\d+)\s*sec",
                r"over (\d+)\s*sec", r"(\d+)\s*sec\b(?=[^.]*remaining)"):
        m = re.search(pat, tooltip)
        if m:
            return int(m.group(1))
    return None


def _parse_class(tooltip: str) -> Optional[str]:
    m = re.search(r"Requires (" + "|".join(_CLASSES) + r")\b", tooltip)
    return m.group(1).upper().replace(" ", "_") if m else None


def _parse_dispel_type(buff: str) -> Optional[str]:
    # The buff/debuff block tags the aura's dispel school in a <b class="q">.
    m = re.search(r'class="q">(Magic|Curse|Poison|Disease)<', buff)
    return m.group(1) if m else None


def _parse_description(tooltip: str) -> Optional[str]:
    m = re.search(r'<div class="q">(.*?)</div>', tooltip, re.S)
    if not m:
        return None
    text = re.sub(r"<[^>]+>", " ", m.group(1))
    text = unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def scrape(spell_id: int, *, details: bool = True) -> dict:
    """Scrape one spell. Returns the factual fields we can extract (or name=None
    if the id doesn't resolve). With ``details`` (default) it also pulls the full
    page's ``#spelldetails`` table (damage school, GCD, mechanic, effects, ...).
    """
    data = _fetch_raw(spell_id)
    name = data.get("name") or None
    tooltip = data.get("tooltip", "") or ""
    buff = data.get("buff", "") or ""
    out = {
        "spellID": spell_id,
        "name": name,
        "icon": data.get("icon"),
        "class": _parse_class(tooltip),
        "cooldown": _parse_cooldown(tooltip),
        "castTime": _parse_cast_time(tooltip),
        "duration": _parse_duration(tooltip) or _parse_duration(buff),
        "range": _parse_range(tooltip),
        "cost": _parse_cost(tooltip),
        "dispelType": _parse_dispel_type(buff),
        "description": _parse_description(tooltip),
    }
    if details and name:
        out.update(parse_details(_fetch_page(spell_id)))
    return out


if __name__ == "__main__":
    import sys
    for sid in (sys.argv[1:] or ["6215", "29166"]):
        print(json.dumps(scrape(int(sid)), indent=2, ensure_ascii=False))
