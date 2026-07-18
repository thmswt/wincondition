"""LLM coaching — turn the Stage-6 prompt into a written report.

Per ARCHITECTURE.md, the web app is where the Claude call actually happens; the
analyzer only ever produces the structured prompt (it never sends the raw log).
This module is the single seam to the model.

**Auth without an API key.** The default provider shells out to the local
**Claude Code CLI** (`claude -p`), which authenticates with the user's Claude
Pro/Max subscription — no `ANTHROPIC_API_KEY` needed. We run it headless: prompt
on stdin, JSON out, model pinned, and every tool disabled so it's a pure one-shot
completion (no filesystem/web access, no agentic loop). Swapping to the Anthropic
API later is a second provider behind the same `generate()` surface.

The model reasons from the supplied match data + its own TBC arena knowledge,
plus the curated Brain matchup guide for this comp matchup when one exists
(`matchupKnowledge`, injected at prompt-render time in `routers/matches.py`).
Embedding-based semantic RAG (pgvector) is still deferred.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime

DEFAULT_MODEL = "claude-sonnet-5"

# Headless completion must not touch tools — it's text-in, text-out.
_NO_TOOLS = ["Bash", "Read", "Edit", "Write", "Glob", "Grep", "WebFetch",
             "WebSearch", "Task", "TodoWrite", "NotebookEdit"]

_SYSTEM = (
    "You are an expert World of Warcraft: The Burning Crusade arena coach. "
    "Base your analysis strictly on the structured match data provided and your "
    "own TBC 2v2/3v3 arena knowledge. Do not use any tools and do not ask "
    "questions — respond directly with the report in concise Markdown."
)


class CoachError(RuntimeError):
    """Raised when report generation fails (CLI missing, timeout, model error)."""


def _claude_bin() -> str | None:
    return os.environ.get("WINCONDITION_CLAUDE_BIN") or shutil.which("claude")


def available() -> bool:
    """True if a coaching backend is reachable (used to gate the UI button)."""
    return provider() == "claude_cli" and _claude_bin() is not None


def provider() -> str:
    return os.environ.get("WINCONDITION_LLM_PROVIDER", "claude_cli")


def generate(prompt: str, *, model: str = DEFAULT_MODEL,
             timeout: float = 300.0) -> dict:
    """Run the coaching prompt through the model. Returns the report payload.

    Raises CoachError on any failure so the route can surface a clean message.
    """
    if not prompt or not prompt.strip():
        raise CoachError("empty prompt — nothing to send to the model")

    prov = provider()
    if prov != "claude_cli":
        raise CoachError(f"unsupported LLM provider: {prov!r}")

    binpath = _claude_bin()
    if not binpath:
        raise CoachError(
            "Claude Code CLI not found. Install it (claude.ai/code) and sign in "
            "with your subscription, or set WINCONDITION_CLAUDE_BIN."
        )

    cmd = [binpath, "-p", "--model", model, "--output-format", "json",
           "--append-system-prompt", _SYSTEM, "--disallowed-tools", *_NO_TOOLS]
    # Windows npm shims are .cmd/.bat and can't be CreateProcess'd directly.
    if os.name == "nt" and binpath.lower().endswith((".cmd", ".bat")):
        cmd = ["cmd", "/c", *cmd]

    try:
        proc = subprocess.run(
            cmd, input=prompt, capture_output=True, text=True,
            encoding="utf-8", timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise CoachError(f"model call timed out after {timeout:.0f}s") from exc
    except OSError as exc:
        raise CoachError(f"failed to launch claude: {exc}") from exc

    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "").strip()
        raise CoachError(f"claude exited {proc.returncode}: {msg[:300]}")

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise CoachError(f"unparseable model output: {proc.stdout[:200]!r}") from exc

    if data.get("is_error"):
        raise CoachError(f"model error: {data.get('result') or data.get('subtype')}")

    text = (data.get("result") or "").strip()
    if not text:
        raise CoachError("model returned an empty report")

    return {
        "text": text,
        "model": model,
        "provider": "claude_cli",
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        # The CLI's JSON also carries usage/cost/timing - defensive .get()
        # throughout so a future CLI field rename/removal degrades to None
        # rather than breaking generation. Feeds observability.py's Langfuse
        # generation observations; also just useful on its own (real
        # per-report/per-chat-turn cost).
        "usage": data.get("usage"),
        "costUsd": data.get("total_cost_usd"),
        "durationMs": data.get("duration_ms"),
    }
