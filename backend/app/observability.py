"""LLM tracing — Langfuse Cloud (free Hobby tier), tracing only.

Manual instrumentation, not SDK auto-instrumentation: `coach.py: generate()`
shells out to the local Claude Code CLI (subprocess), not the Anthropic SDK,
so there's no client for Langfuse to auto-wrap.

Gate-by-availability, matching `coach.available()`/`chat.available()`/
`embeddings.available()`: `available()` is a pure env-var presence check (no
network round trip), and every helper below degrades to a silent no-op when
it's false, so call sites never need their own `if observability.available()`
branch — they just always call `trace()`/`generation()`/`span()` and it's
inert without a Langfuse key pair configured. Prompt management and
evaluation are deliberately out of scope here — see the session that added
this for why (git stays the prompt source of truth; evals run over these
traces later with no separate integration).
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Iterator


def available() -> bool:
    return bool(os.environ.get("LANGFUSE_PUBLIC_KEY")) and \
        bool(os.environ.get("LANGFUSE_SECRET_KEY"))


class _NoopObservation:
    """Stand-in for a Langfuse observation when tracing isn't configured —
    every call is a harmless no-op so call sites don't need to branch."""

    def update(self, **_kwargs: Any) -> "_NoopObservation":
        return self


@contextmanager
def trace(name: str, *, session_id: str | None = None,
         metadata: dict | None = None) -> Iterator[Any]:
    """Root observation for one logical operation (a coaching-report
    generation, one chat turn). `session_id` groups related traces — e.g.
    every turn of one match's chat thread — under one conversation in the
    Langfuse UI. Nest `generation()`/`span()` calls inside this `with` block;
    they attach to it automatically via the SDK's active-span context.
    """
    if not available():
        yield _NoopObservation()
        return

    from langfuse import get_client, propagate_attributes
    client = get_client()
    with client.start_as_current_observation(
        name=name, as_type="span", metadata=metadata
    ) as root:
        if session_id:
            with propagate_attributes(session_id=session_id):
                yield root
        else:
            yield root
    client.flush()  # request-response backend, not a long-running daemon — flush promptly


@contextmanager
def generation(name: str, *, model: str, input: Any = None,
              metadata: dict | None = None) -> Iterator[Any]:
    """Nested LLM-call observation. Must be entered inside an active
    `trace()` context to nest correctly; no-ops when tracing isn't
    configured. Call `.update(output=..., usage_details=..., cost_details=...)`
    on the yielded object once the model call returns."""
    if not available():
        yield _NoopObservation()
        return

    from langfuse import get_client
    with get_client().start_as_current_observation(
        name=name, as_type="generation", model=model, input=input, metadata=metadata
    ) as gen:
        yield gen


@contextmanager
def span(name: str, *, as_type: str = "span", input: Any = None,
        metadata: dict | None = None) -> Iterator[Any]:
    """Nested non-LLM step observation (e.g. RAG retrieval — pass
    `as_type="retriever"` for Langfuse's dedicated retrieval rendering).
    Must be entered inside an active `trace()` context to nest correctly."""
    if not available():
        yield _NoopObservation()
        return

    from langfuse import get_client
    with get_client().start_as_current_observation(
        name=name, as_type=as_type, input=input, metadata=metadata
    ) as sp:
        yield sp
