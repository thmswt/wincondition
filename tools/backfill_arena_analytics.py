#!/usr/bin/env python3
"""Backfill ArenaAnalytics enrichment onto already-ingested matches.

Adds faction/race/rated-or-skirmish/MMR/rating (analyzer/arena_analytics.py)
to matches ingested before this feature existed, ingested without
`WINCONDITION_ARENA_ANALYTICS_PATH` configured, or ingested while the addon's
SavedVariables file was stale (see backend/app/routers/matches.py's
changed-snapshot trigger, which runs this same logic automatically going forward
whenever a fresh snapshot arrives with a match upload — this script is for
a one-off manual catch-up, e.g. after configuring the path for the first
time).

A thin CLI wrapper around `backend.app.ingest.backfill_arena_analytics` —
that function does the actual work (re-deriving each match's full-precision
Replay from its preserved raw log segment, correlating, and re-saving), so
this script doesn't duplicate it (an earlier version of this script did,
and had drifted out of sync with Phase A's per-user store signatures).

Run (from the repo root, with WINCONDITION_STORAGE=postgres):
    python tools/backfill_arena_analytics.py <user-id> "<path to ArenaAnalytics.lua>"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.app import ingest  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("user_id", help="owner of the matches to backfill "
                                    "(ignored under WINCONDITION_STORAGE=file)")
    ap.add_argument("arena_analytics_path", help="path to ArenaAnalytics.lua")
    ap.add_argument("--limit", type=int, default=10_000,
                    help="max unenriched matches to consider (default: 10000, "
                         "effectively unlimited for manual runs)")
    args = ap.parse_args()

    path = Path(args.arena_analytics_path)
    if not path.is_file():
        print(f"no such file: {path}", file=sys.stderr)
        return 1

    count = ingest.backfill_arena_analytics(args.user_id, path, limit=args.limit)
    print(f"enriched {count} match(es)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
