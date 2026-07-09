"""Wrapper around the analyzer pipeline.

The whole point of keeping the backend in Python is that it can *import* the
pipeline instead of shelling out to analyze.py or reimplementing anything. This
module is the single seam between the web layer and `analyzer/`; if the pipeline
signature changes, it changes here only.
"""

from __future__ import annotations

from . import config  # noqa: F401  (side effect: puts repo root on sys.path)

from analyzer import replay as replay_mod
from analyzer import state as state_mod
from analyzer import events as events_mod
from analyzer import mistakes as mistakes_mod
from analyzer import stats as stats_mod
from analyzer import context as context_mod
from analyzer import arf as arf_mod


def build_replay_only(path: str):
    """Stage 1 only - roster, gate-open timestamp, comps, winner.

    Cheap relative to the rest of the pipeline (no state engine / events /
    mistakes / stats / context), so callers that just need identity data
    (`Replay.match_key()`) can decide whether the expensive stages are worth
    running before committing to them - see `backend/app/ingest.py`'s
    duplicate-match check.
    """
    return replay_mod.build_replay(path)


def analyze_replay(replay, include_raw: bool = False) -> tuple[dict, str]:
    """Stages 2-6 over an already-built Replay. Returns (arf_document, llm_prompt)."""
    engine = state_mod.StateEngine(replay).run()
    arena_events = events_mod.detect_all(replay, engine)
    mistakes = mistakes_mod.detect_mistakes(replay, engine, arena_events)
    statistics = stats_mod.build_stats(replay, engine, arena_events)
    context = context_mod.build_context(
        replay, engine, arena_events, mistakes, statistics
    )
    doc = arf_mod.build_arf(
        replay, engine, arena_events, mistakes, statistics, context,
        include_raw=include_raw,
    )
    prompt = context_mod.build_llm_prompt(context)
    return doc, prompt


def analyze_log(path: str, include_raw: bool = False) -> tuple[dict, str]:
    """Run the full deterministic pipeline over a combat log.

    Returns (arf_document, llm_prompt). Mirrors analyze.run() + arf.build_arf;
    the LLM call itself stays deferred (Phase 1), so we just return the prompt.
    """
    return analyze_replay(build_replay_only(path), include_raw=include_raw)


def build_prompt(context: dict) -> str:
    """Render the Stage-6 LLM prompt from a stored coachingContext.

    Used at coaching-generation time so prompt changes take effect for existing
    matches without re-running the pipeline (the context is already in the ARF).
    """
    return context_mod.build_llm_prompt(context)
