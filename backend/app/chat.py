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
from pathlib import Path

from . import embeddings
from .db import connection

_TEMPLATE_PATH = Path(__file__).resolve().parent.parent.parent / "CHAT_PROMPT_TEMPLATE.md"
# Same marker convention as analyzer/context.py's report prompt - see that
# module's comment for why the markers must sit alone on their own line.
_PROMPT_START = "\n<!-- PROMPT START -->\n"
_PROMPT_END = "\n<!-- PROMPT END -->\n"


def available() -> bool:
    backend = os.environ.get("ARENACOACH_STORAGE", "file").strip().lower()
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
