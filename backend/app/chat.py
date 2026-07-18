"""Coach Chat storage — per-match conversation history (Phase 2 RAG).

Postgres-only by design: RAG retrieval needs pgvector, so there's no
file-mode chat to dispatch to (unlike `store.py`'s file/postgres switch for
matches). `available()` gates the feature the same way `coach.available()`
already gates the coaching-report button — check it before showing/using
chat UI rather than letting a request fail.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from analyzer import classes as classes_mod

from . import embeddings
from .db import connection

_TEMPLATE_PATH = Path(__file__).resolve().parent.parent.parent / "CHAT_PROMPT_TEMPLATE.md"
# Same marker convention as analyzer/context.py's report prompt - see that
# module's comment for why the markers must sit alone on their own line.
_PROMPT_START = "\n<!-- PROMPT START -->\n"
_PROMPT_END = "\n<!-- PROMPT END -->\n"


def available() -> bool:
    backend = os.environ.get("WINCONDITION_STORAGE", "file").strip().lower()
    return backend in ("pg", "postgres", "postgresql") and embeddings.available()


def history(match_id: str) -> list[dict]:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT role, content, sources, at_seconds, created_at "
            "FROM match_chat_messages WHERE match_id = %s ORDER BY created_at, id",
            (match_id,),
        )
        rows = cur.fetchall()
    return [
        {"role": r[0], "content": r[1], "sources": r[2],
         "atSeconds": r[3], "createdAt": r[4].isoformat()}
        for r in rows
    ]


def _load_template() -> str:
    text = _TEMPLATE_PATH.read_text(encoding="utf-8")
    start = text.index(_PROMPT_START) + len(_PROMPT_START)
    end = text.index(_PROMPT_END)
    return text[start:end].strip("\n")


# Deliberately narrow: full class display names always match, but only a
# couple of very safe abbreviations are added on top. "lock" (Warlock) and
# "sham" (Shaman) are excluded even though they're common in-game shorthand,
# because they collide with real arena terminology a user would type in
# this exact chat ("stun lock", "CC lock") or plain English words - a missed
# colloquial mention (question just gets answered as on-topic) is a much
# better failure mode here than blocking a legitimate on-topic question.
_CLASS_ALIASES = {"paladin": ["pala", "pally"]}

_class_patterns: list[tuple[str, "re.Pattern[str]"]] | None = None


def _get_class_patterns() -> list[tuple[str, "re.Pattern[str]"]]:
    """(class_id, compiled whole-word pattern) for every class's display
    name plus its alias list, built once from analyzer.classes.all_classes()
    (the source of truth) rather than a separately hardcoded class list."""
    global _class_patterns
    if _class_patterns is None:
        patterns = []
        for rec in classes_mod.all_classes():
            words = [rec["name"], *_CLASS_ALIASES.get(rec["name"].lower(), [])]
            for w in words:
                patterns.append(
                    (rec["id"], re.compile(rf"\b{re.escape(w)}\b", re.IGNORECASE)))
        _class_patterns = patterns
    return _class_patterns


def mentioned_classes(text: str) -> set[str]:
    """Class ids whose display name or alias appears as a whole word in
    `text`, case-insensitive (see `_CLASS_ALIASES` for why the alias list is
    kept narrow)."""
    return {cid for cid, pat in _get_class_patterns() if pat.search(text)}


def off_topic_classes(message: str, roster: set[str]) -> set[str]:
    """Classes mentioned in `message` that aren't part of this match's
    roster (`roster` = this match's friendly+enemy player classes). Empty
    means on-topic - either no class was named at all (the common case,
    e.g. "why did we lose") or every class named actually appears in this
    match."""
    return mentioned_classes(message) - roster


def off_topic_reply(off_topic: set[str], roster: set[str], meta: dict) -> str:
    """Canned, match-aware reply for a question naming a class outside this
    match's roster - used instead of calling rag.search()/coach.generate()
    (see routers/matches.py: post_chat())."""
    def _names(ids: set[str]) -> str:
        return ", ".join(sorted(
            (classes_mod.class_record(i) or {}).get("name", i) for i in ids))

    friendly_comp = meta.get("friendlyComp") or "?"
    enemy_comp = meta.get("enemyComp") or "?"
    return (
        f"This looks like a question about {_names(off_topic)}, but this "
        f"match is {friendly_comp} vs {enemy_comp} ({_names(roster)}) — I "
        "can only ground answers in the match you're viewing. Try the Comps "
        "or Brain guides for general matchup strategy, or open a match "
        "against that comp to ask here."
    )


def context_up_to(ctx: dict, at_seconds: float) -> dict:
    """`ctx` (a match's coachingContext) narrowed to what had already
    happened by `at_seconds` — so a moment-scoped question is answered
    without spoilers from later in the match. Only the five timeline/
    event-list fields are windowed (each entry carries a `t`); `match`/
    `statistics`/`matchupKnowledge` stay whole-match, since they're
    cumulative/reference data with no per-event "up to now" breakdown
    available from stored data."""
    windowed = dict(ctx)
    for key in ("importantEvents", "cooldownTimeline", "purgeTimeline",
               "detectedMistakes", "positivePlays"):
        windowed[key] = [e for e in ctx.get(key) or [] if e.get("t", 0) <= at_seconds]
    return windowed


def render_prompt(match_context: dict, retrieved: list[dict],
                  history_msgs: list[dict], question: str,
                  moment: dict | None = None) -> str:
    """Render CHAT_PROMPT_TEMPLATE.md for one turn. `match_context` is a
    match's stored `coachingContext` (same shape the full report prompt
    uses — match/statistics/timelines/importantEvents/detectedMistakes/
    positivePlays), already narrowed via `context_up_to()` by the caller if
    this turn is moment-scoped; `retrieved` is `rag.search()`'s result for
    `question`; `history_msgs` is prior turns from `history()`, oldest
    first; `moment` is the optional {t, clock, windowSeconds,
    nearbyArenaEvents, nearbyCasts} block for a timestamp-scoped question
    (see routers/matches.py: post_chat()), or None for a whole-match one."""
    conv = "\n".join(f"{m['role']}: {m['content']}" for m in history_msgs) \
        or "(none yet - this is the first message)"
    knowledge = "\n\n".join(
        f"[{d['docType']}] {d['title']}\n{d['content']}" for d in retrieved
    ) or "(nothing retrieved for this question)"
    moment_block = (
        json.dumps(moment, indent=2, ensure_ascii=False) if moment is not None
        else "(no specific moment selected for this question)"
    )

    prompt = _load_template()
    prompt = prompt.replace(
        "{{MATCH_DATA}}",
        json.dumps(match_context, indent=2, ensure_ascii=False))
    prompt = prompt.replace("{{RETRIEVED_KNOWLEDGE}}", knowledge)
    prompt = prompt.replace("{{CONVERSATION}}", conv)
    prompt = prompt.replace("{{MOMENT_CONTEXT}}", moment_block)
    prompt = prompt.replace("{{QUESTION}}", question)
    return prompt


def append(match_id: str, role: str, content: str,
          sources: list[dict] | None = None,
          at_seconds: float | None = None) -> dict:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO match_chat_messages (match_id, role, content, sources, at_seconds) "
            "VALUES (%s, %s, %s, %s, %s) "
            "RETURNING role, content, sources, at_seconds, created_at",
            (match_id, role, content,
             json.dumps(sources) if sources is not None else None,
             at_seconds),
        )
        row = cur.fetchone()
        conn.commit()
    return {"role": row[0], "content": row[1], "sources": row[2],
            "atSeconds": row[3], "createdAt": row[4].isoformat()}
