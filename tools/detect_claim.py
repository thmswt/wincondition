#!/usr/bin/env python3
"""
WinCondition - character-claim detector (standalone, offline test of the
claim mechanism without starting the desktop watcher client).

Every combat-log event's unit-flags field carries a
COMBATLOG_OBJECT_AFFILIATION_MINE bit (0x1), set only on units the *local*
WoW client controls - not even a same-party ally, which carries 0x2 instead.
This is the exact mechanism the desktop watcher's live claim flow relies on
(client/src/main/watcher/claim.ts's `ClaimDetector`) to identify "you" in a
combat log with certainty, no typed name/realm required and no risk of
matching a teammate. `analyzer/parser.py` already decodes `src_flags`/
`dst_flags` as ints (`FLAG_AFFILIATION_MINE`, `FLAG_TYPE_PLAYER`), so this
script is a thin scan over `parser.parse_file`, not a reimplementation.

Point it at any WoWCombatLog*.txt (or the sample at logs/WoWCombatLog.txt)
to see which player it would claim, and optionally exercise the real backend
claim endpoints end to end (POST /characters/claims -> confirm) the same way
the desktop client does - useful for testing the claim feature without
running Electron.

Usage:
    python tools/detect_claim.py                          # sample log
    python tools/detect_claim.py path/to/WoWCombatLog.txt
    python tools/detect_claim.py --claim --api-key ac_live_...
    python tools/detect_claim.py --claim --api-key ac_live_... \\
        --backend-url http://localhost:8000
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer import parser  # noqa: E402

DEFAULT_LOG = ROOT / "logs" / "WoWCombatLog.txt"

_MINE_MASK = parser.FLAG_TYPE_PLAYER | parser.FLAG_AFFILIATION_MINE


def detect(path: Path) -> tuple[str, str, int] | None:
    """Returns (guid, name, line_no) for the first MINE-flagged player unit
    in `path`, or None if the whole log never carries one (e.g. a log from
    someone else's client, or advanced combat logging wasn't enabled)."""
    for ev in parser.parse_file(str(path)):
        if ev.src_guid.startswith("Player-") and (ev.src_flags & _MINE_MASK) == _MINE_MASK:
            return ev.src_guid, ev.src_name, ev.line_no
        if ev.dst_guid.startswith("Player-") and (ev.dst_flags & _MINE_MASK) == _MINE_MASK:
            return ev.dst_guid, ev.dst_name, ev.line_no
    return None


def do_claim(backend_url: str, api_key: str, guid: str, name: str) -> None:
    """Exercises the real claim endpoints (backend/app/routers/characters.py)
    exactly as the desktop client would after detection - lets you test the
    whole feature (including the 409-on-conflict / already-claimed path)
    without Electron."""
    import urllib.error
    import urllib.request
    import json

    def call(method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            backend_url.rstrip("/") + path, data=data, method=method,
            headers={"Authorization": f"Bearer {api_key}",
                     "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            sys.exit(f"error: {method} {path} -> HTTP {e.code}: {e.read().decode()}")

    session = call("POST", "/characters/claims")
    print(f"started claim session {session['claimId']} (expires {session['expiresAt']})")

    confirmed = call("POST", f"/characters/claims/{session['claimId']}/confirm",
                      {"guid": guid, "name": name})
    character = confirmed["character"]
    print(f"claimed: {character['name']}  (id={character['id']}, "
          f"active={character['isActive']})")


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log", nargs="?", default=str(DEFAULT_LOG),
                     help=f"path to a WoWCombatLog*.txt (default: {DEFAULT_LOG})")
    ap.add_argument("--claim", action="store_true",
                     help="also submit the detected character to the real "
                          "backend claim endpoints (requires --api-key)")
    ap.add_argument("--api-key", help="ac_live_... API key (Settings -> API Keys)")
    ap.add_argument("--backend-url", default="http://localhost:8000")
    args = ap.parse_args()

    log_path = Path(args.log)
    if not log_path.is_file():
        sys.exit(f"error: no such file: {log_path}")

    result = detect(log_path)
    if result is None:
        sys.exit("no MINE-flagged player found - is this an advanced-logging "
                  "combat log from your own client?")

    guid, name, line_no = result
    print(f"detected: {name}  (guid={guid}, first seen at line {line_no})")

    if args.claim:
        if not args.api_key:
            sys.exit("error: --claim requires --api-key")
        do_claim(args.backend_url, args.api_key, guid, name)


if __name__ == "__main__":
    main()
