"""LLM coaching — turn the Stage-6 prompt into a written report.

Per ARCHITECTURE.md, the web app is where the Claude call actually happens; the
analyzer only ever produces the structured prompt (it never sends the raw log).
This module is the single seam to the model.

Three providers behind the same `generate()` surface, selected by
`WINCONDITION_LLM_PROVIDER`:

- **`claude_cli`** (default) — shells out to the local Claude Code CLI
  (`claude -p`), authenticated via whichever Claude Pro/Max subscription is
  active on the machine. No per-user isolation, so this only works for
  single-machine local dev.
- **`anthropic_api`** — calls the Anthropic Messages API directly with a
  server-held `ANTHROPIC_API_KEY`. Required for a hosted/multi-tenant
  deployment (a headless server has no interactive Claude Code login to
  shell out to).
- **`openrouter`** — calls OpenRouter's OpenAI-compatible chat/completions
  endpoint with a server-held `OPENROUTER_API_KEY`, defaulting to a `:free`
  model (`DEFAULT_OPENROUTER_MODEL`, overridable via
  `WINCONDITION_OPENROUTER_MODEL`). Zero-cost local dev alternative to
  `anthropic_api`, at the cost of the free tier's rate limits and
  less-predictable model quality — `_generate_openrouter` retries on 429.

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
import time
import urllib.error
import urllib.request
from datetime import datetime

DEFAULT_MODEL = "claude-sonnet-5"

# OpenRouter's free-models auto-router — randomly picks one of the currently
# available free models per request, so it never goes stale the way pinning
# a specific ":free" slug would. Pin one via WINCONDITION_OPENROUTER_MODEL
# (e.g. "google/gemma-4-31b-it:free") for consistent model/quality instead.
DEFAULT_OPENROUTER_MODEL = "openrouter/free"
_OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
# Free-tier models are explicitly rate-limited; a single interactive
# report/chat call gets a short retry, not embeddings.py's bulk-backfill
# schedule.
_OPENROUTER_RETRY_BACKOFF = (5.0, 10.0, 15.0)
# Higher than _MAX_TOKENS: reasoning models spend part of this budget on an
# internal reasoning pass before the visible report, even at low effort.
_OPENROUTER_MAX_TOKENS = 16384

# Headless completion must not touch tools — it's text-in, text-out.
_NO_TOOLS = ["Bash", "Read", "Edit", "Write", "Glob", "Grep", "WebFetch",
             "WebSearch", "Task", "TodoWrite", "NotebookEdit"]

_SYSTEM = (
    "You are an expert World of Warcraft: The Burning Crusade arena coach. "
    "Base your analysis strictly on the structured match data provided and your "
    "own TBC 2v2/3v3 arena knowledge. Do not use any tools and do not ask "
    "questions — respond directly with the report in concise Markdown."
)

# Coaching reports are prose, not agentic tool loops — a generous flat budget
# comfortably covers even a long report without needing to stream.
_MAX_TOKENS = 8192


class CoachError(RuntimeError):
    """Raised when report generation fails (CLI missing, timeout, model error)."""


def _claude_bin() -> str | None:
    return os.environ.get("WINCONDITION_CLAUDE_BIN") or shutil.which("claude")


def available() -> bool:
    """True if a coaching backend is reachable (used to gate the UI button)."""
    prov = provider()
    if prov == "claude_cli":
        return _claude_bin() is not None
    if prov == "anthropic_api":
        return bool(os.environ.get("ANTHROPIC_API_KEY"))
    if prov == "openrouter":
        return bool(os.environ.get("OPENROUTER_API_KEY"))
    return False


def provider() -> str:
    return os.environ.get("WINCONDITION_LLM_PROVIDER", "claude_cli")


def default_model() -> str:
    """The model `generate()` uses when no explicit override is passed —
    provider-aware, since `openrouter`'s model namespace (`vendor/name:free`)
    has nothing to do with `DEFAULT_MODEL`."""
    if provider() == "openrouter":
        return os.environ.get("WINCONDITION_OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL)
    return DEFAULT_MODEL


def generate(prompt: str, *, model: str | None = None,
             timeout: float = 300.0) -> dict:
    """Run the coaching prompt through the model. Returns the report payload.

    Raises CoachError on any failure so the route can surface a clean message.
    """
    if not prompt or not prompt.strip():
        raise CoachError("empty prompt — nothing to send to the model")

    model = model or default_model()
    prov = provider()
    if prov == "claude_cli":
        return _generate_claude_cli(prompt, model=model, timeout=timeout)
    if prov == "anthropic_api":
        return _generate_anthropic_api(prompt, model=model, timeout=timeout)
    if prov == "openrouter":
        return _generate_openrouter(prompt, model=model, timeout=timeout)
    raise CoachError(f"unsupported LLM provider: {prov!r}")


def _generate_claude_cli(prompt: str, *, model: str, timeout: float) -> dict:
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


def _generate_anthropic_api(prompt: str, *, model: str, timeout: float) -> dict:
    import anthropic

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise CoachError(
            "ANTHROPIC_API_KEY not set (required when "
            "WINCONDITION_LLM_PROVIDER=anthropic_api)."
        )

    client = anthropic.Anthropic(api_key=api_key, timeout=timeout)
    started = time.monotonic()
    try:
        message = client.messages.create(
            model=model,
            max_tokens=_MAX_TOKENS,
            system=_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.APIStatusError as exc:
        raise CoachError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise CoachError(f"Anthropic API unreachable: {exc}") from exc
    duration_ms = round((time.monotonic() - started) * 1000)

    if message.stop_reason == "refusal":
        raise CoachError("model declined to generate a report for this match")

    text = "".join(block.text for block in message.content if block.type == "text").strip()
    if not text:
        raise CoachError("model returned an empty report")

    usage = message.usage
    return {
        "text": text,
        "model": model,
        "provider": "anthropic_api",
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "usage": {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cache_creation_input_tokens": usage.cache_creation_input_tokens,
            "cache_read_input_tokens": usage.cache_read_input_tokens,
        },
        # The Messages API doesn't return a cost figure the way the Claude Code
        # CLI's JSON output does — leave unset rather than hardcoding a pricing
        # table that would silently drift from Anthropic's actual rates.
        "costUsd": None,
        "durationMs": duration_ms,
    }


def _generate_openrouter(prompt: str, *, model: str, timeout: float) -> dict:
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise CoachError(
            "OPENROUTER_API_KEY not set (required when "
            "WINCONDITION_LLM_PROVIDER=openrouter). Get a free key at "
            "https://openrouter.ai/settings/keys."
        )

    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": prompt},
        ],
        # Reasoning-capable free models (e.g. openai/gpt-oss-20b) otherwise
        # burn the whole max_tokens budget on the hidden reasoning trace and
        # never emit message.content. exclude just omits that trace from the
        # response (still costs the same tokens/latency either way) — we
        # never read message.reasoning, so no reason to have it sent back.
        # A higher ceiling than _MAX_TOKENS gives the reasoning pass headroom
        # without starving the final content.
        "max_tokens": _OPENROUTER_MAX_TOKENS,
        "reasoning": {"effort": "medium", "exclude": True},
        "stream": False,
    }).encode("utf-8")
    req = urllib.request.Request(
        _OPENROUTER_URL, data=body, method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "X-Title": "WinCondition",
        },
    )

    started = time.monotonic()
    last: urllib.error.HTTPError | None = None
    data: dict | None = None
    for attempt, backoff in enumerate((0.0, *_OPENROUTER_RETRY_BACKOFF)):
        if attempt:
            wait = backoff
            retry_after = last.headers.get("Retry-After") if last and last.headers else None
            if retry_after:
                try:
                    wait = max(wait, float(retry_after))
                except ValueError:
                    pass
            time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            if exc.code != 429:
                detail = exc.read().decode("utf-8", "replace")[:300]
                raise CoachError(f"OpenRouter API error {exc.code}: {detail}") from exc
            last = exc
        except urllib.error.URLError as exc:
            raise CoachError(f"OpenRouter API unreachable: {exc.reason}") from exc
    else:
        detail = last.read().decode("utf-8", "replace")[:300] if last else "?"
        raise CoachError(
            f"OpenRouter API rate-limited after {len(_OPENROUTER_RETRY_BACKOFF)} "
            f"retries: {detail}")
    duration_ms = round((time.monotonic() - started) * 1000)

    if data.get("error"):
        raise CoachError(f"OpenRouter API error: {data['error']}")

    choices = data.get("choices") or []
    message = choices[0].get("message", {}) if choices else {}
    text = (message.get("content") or "").strip()
    if not text:
        finish_reason = choices[0].get("finish_reason") if choices else None
        raise CoachError(
            f"model returned an empty report (finish_reason={finish_reason!r}, "
            f"had_reasoning={bool(message.get('reasoning'))})")

    return {
        "text": text,
        # OpenRouter echoes back the model that actually served the
        # request, which can differ from the requested slug.
        "model": data.get("model", model),
        "provider": "openrouter",
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "usage": data.get("usage"),
        "costUsd": 0.0,
        "durationMs": duration_ms,
    }
