#!/usr/bin/env python3
"""WinCondition - offline analysis CLI.

Runs the full deterministic pipeline over a WoW combat log and writes the
versioned ARF replay plus the LLM coaching prompt. The LLM call itself is not
made here (the prompt is emitted so any model/runtime can produce the report).

Usage:
    python analyze.py logs/WoWCombatLog.txt
    python analyze.py logs/WoWCombatLog.txt --out out/match --raw
    python analyze.py logs/WoWCombatLog.txt --summary    # human-readable digest

Outputs (under --out, default "out/replay"):
    <out>.arf.json     ARF replay document
    <out>.prompt.txt   ready-to-send LLM coaching prompt
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from analyzer import replay as replay_mod
from analyzer import state as state_mod
from analyzer import events as events_mod
from analyzer import mistakes as mistakes_mod
from analyzer import stats as stats_mod
from analyzer import context as context_mod
from analyzer import arf as arf_mod
from analyzer import arena_analytics as arena_analytics_mod


def run(path: str, arena_analytics_path: str | None = None):
    replay = replay_mod.build_replay(path)
    if arena_analytics_path:
        aa_matches = arena_analytics_mod.load_matches(arena_analytics_path)
        aa_match = arena_analytics_mod.find_match(aa_matches, replay)
        if aa_match:
            arena_analytics_mod.enrich_replay(replay, aa_match)
    engine = state_mod.StateEngine(replay).run()
    arena_events = events_mod.detect_all(replay, engine)
    mistakes = mistakes_mod.detect_mistakes(replay, engine, arena_events)
    statistics = stats_mod.build_stats(replay, engine, arena_events)
    context = context_mod.build_context(replay, engine, arena_events,
                                        mistakes, statistics)
    return replay, engine, arena_events, mistakes, statistics, context


def print_summary(replay, engine, arena_events, mistakes, statistics, context):
    m = replay.metadata()
    print(f"\n=== {context['match']['matchup']}  ({m['bracket']}) ===")
    print(f"Map: {m['map']}   Length: {context['match']['length']}   "
          f"Winner: {m['winner']}")
    print("Players:")
    for p in m["players"]:
        died = f" (died {p['diedAt']:.0f}s)" if p["diedAt"] is not None else ""
        print(f"  - {p['name']:<14} {p['class'] or '?':<8} {p['team']}{died}")

    print(f"\nArena events: {len(arena_events)}   "
          f"Snapshots: {len(engine.snapshots)}")
    print("\nImportant timeline:")
    for e in context["importantEvents"]:
        print(f"  {e['clock']:>5}  {e['text']}")

    print(f"\nDetected mistakes ({len(mistakes)}):")
    for mi in mistakes:
        print(f"  [{mi['severity']:>6}|conf {mi['confidence']:.2f}] "
              f"{mi['clock']:>5} {mi['category']}: {mi['title']}")
        print(f"          {mi['reason']}")

    print("\nPositive plays:")
    for p in context["positivePlays"]:
        print(f"  {p['clock']:>5}  {p['text']}")

    cds = context["cooldownTimeline"]
    print(f"\nCooldown timeline ({len(cds)} notable uses, first 12):")
    for c in cds[:12]:
        print(f"  {c['clock']:>5}  {c['player']} {c['spell']} ({c['team']})")

    purges = context["purgeTimeline"]
    print(f"\nPurged-cooldown timeline ({len(purges)}):")
    for p in purges:
        others = ", ".join(p["otherBuffs"]) if p["otherBuffs"] else "no other buffs"
        print(f"  {p['clock']:>5}  {p['source']} purged {p['removed']} off "
              f"{p['target']}  (other buffs: {others})")

    print("\nStatistics (effective):")
    print("  Damage:", statistics["damageDone"])
    print("  Healing:", statistics["effectiveHealing"])
    print("  CC applied:", statistics["ccApplied"])
    print("  Interrupts:", statistics["interrupts"], " Dispels:", statistics["dispels"])

    print("\nCooldown usage (by spell):")
    for player, spells_ in statistics["cooldownUsage"].items():
        print(f"  {player}: {spells_}")

    print("\nBuff uptime (% of match):")
    for player, auras in statistics["buffUptime"].items():
        print(f"  {player}: {auras}")
    print("Debuff uptime (% of match):")
    for player, auras in statistics["debuffUptime"].items():
        print(f"  {player}: {auras}")
    print()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logfile", help="path to the WoW combat log .txt")
    ap.add_argument("--out", default="out/replay", help="output path prefix")
    ap.add_argument("--raw", action="store_true",
                    help="embed the (large) raw combat log in the ARF file")
    ap.add_argument("--summary", action="store_true",
                    help="print a human-readable digest to stdout")
    ap.add_argument("--arena-analytics", metavar="PATH", default=None,
                    help="optional path to the ArenaAnalytics addon's "
                         "SavedVariables .lua file, to enrich the match with "
                         "faction/race/rated-or-skirmish/MMR/rating when it "
                         "correlates (none of this is in the combat log)")
    args = ap.parse_args()

    if not os.path.isfile(args.logfile):
        sys.exit(f"error: log file not found: {args.logfile}")

    replay, engine, arena_events, mistakes, statistics, context = run(
        args.logfile, args.arena_analytics)

    if args.summary:
        print_summary(replay, engine, arena_events, mistakes, statistics, context)

    doc = arf_mod.build_arf(replay, engine, arena_events, mistakes, statistics,
                            context, include_raw=args.raw)
    prompt = context_mod.build_llm_prompt(context)

    out_dir = os.path.dirname(args.out) or "."
    os.makedirs(out_dir, exist_ok=True)
    arf_path = f"{args.out}.arf.json"
    prompt_path = f"{args.out}.prompt.txt"
    with open(arf_path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
    with open(prompt_path, "w", encoding="utf-8") as fh:
        fh.write(prompt)

    print(f"wrote {arf_path}  ({os.path.getsize(arf_path)//1024} KB)")
    print(f"wrote {prompt_path}")


if __name__ == "__main__":
    main()
