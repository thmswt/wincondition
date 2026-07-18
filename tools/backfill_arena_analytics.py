#!/usr/bin/env python3
"""Backfill ArenaAnalytics enrichment onto already-ingested matches.

Adds faction/race/rated-or-skirmish/MMR/rating (analyzer/arena_analytics.py)
to matches ingested before this feature existed, or ingested without
`WINCONDITION_ARENA_ANALYTICS_PATH` configured.

Unlike `ingest.py`'s going-forward wiring, this re-derives each match's
full-precision `Replay` from its preserved raw log segment
(`backend/uploads/<id>.txt` — every ingested match keeps one, per
`ingest.py`'s docstring) rather than the ARF's rounded `metadata.date`/`.time`
(minute precision only) — correlation against the addon's second-precision
timestamps needs that precision. Only `metadata` is touched (faction/race
live on `metadata.players[]`, the rest are new top-level metadata fields) —
`mistakes`/`statistics`/`coachingContext`/the hypertable sections are
untouched, just re-saved verbatim alongside the patched metadata.

Run (from the repo root, with WINCONDITION_STORAGE=postgres):
    python tools/backfill_arena_analytics.py "<path to ArenaAnalytics.lua>"
    python tools/backfill_arena_analytics.py "<path>" --dry-run
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from analyzer import arena_analytics
from analyzer import replay as replay_mod
from backend.app import config, store  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arena_analytics_path", help="path to ArenaAnalytics.lua")
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would change without writing anything")
    ap.add_argument("--force", action="store_true",
                    help="re-check matches that already have matchType set "
                         "(default: skip them)")
    args = ap.parse_args()

    aa_matches = arena_analytics.load_matches(args.arena_analytics_path)
    print(f"loaded {len(aa_matches)} ArenaAnalytics matches")

    ids = store.list_ids()
    matched = no_raw_log = no_correlation = already_enriched = 0

    for match_id in ids:
        log_path = config.UPLOAD_DIR / f"{match_id}.txt"
        if not log_path.is_file():
            no_raw_log += 1
            continue

        doc = store.load_arf(match_id)
        meta = doc.get("metadata", {})
        if not args.force and meta.get("matchType") is not None:
            already_enriched += 1
            continue

        replay = replay_mod.build_replay(str(log_path))
        aa_match = arena_analytics.find_match(aa_matches, replay)
        if aa_match is None:
            no_correlation += 1
            continue

        arena_analytics.enrich_replay(replay, aa_match)
        doc["metadata"] = replay.metadata()
        matched += 1
        print(f"  {match_id}: {aa_match['matchType']}, mmr={aa_match['mmr']}, "
             f"rating={aa_match['rating']}")

        if not args.dry_run:
            store.save(match_id, doc, store.load_prompt(match_id))

    print()
    suffix = " (dry run - nothing written)" if args.dry_run else ""
    print(f"done: {matched} enriched, {already_enriched} already enriched, "
         f"{no_correlation} no confident correlation, "
         f"{no_raw_log} missing raw log segment{suffix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
