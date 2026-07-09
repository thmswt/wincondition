"""Embedding client — Voyage AI (Phase 2 RAG layer).

`db/init/02_schema.sql`'s `kb_documents`/`match_summaries.embedding` columns
are `vector(1024)`, chosen to match Voyage's embedding models. We use
**voyage-4** specifically: its default output dimension is 1024 (Matryoshka
learning also supports 256/512/2048, but 1024 needs no extra
`output_dimension` parameter, so the schema and the API agree with zero
configuration on either side), and it's one of the models with the first
200M tokens/account free. This repo's entire knowledge base (~130 curated
docs) is roughly 100-300k tokens, so a full backfill costs a fraction of a
cent even outside the free tier — see `db/README.md`.

No SDK dependency: Voyage's embeddings endpoint is a single plain JSON POST,
so this is a thin `urllib.request` wrapper (mirrors `analyzer/wowhead.py`'s
existing stdlib-only HTTP pattern) rather than adding the `voyageai` package
for two HTTP calls.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

MODEL = "voyage-4"
_URL = "https://api.voyageai.com/v1/embeddings"
_BATCH_SIZE = 128  # Voyage's per-request input-count ceiling
_TIMEOUT = 60.0

# A Voyage account with no payment method on file is capped at 3
# requests/minute (still free — just rate-limited), which a multi-batch
# backfill (db/embed_kb.py) will actually hit in practice. Retry on 429 with
# backoff rather than failing outright, mirroring analyzer/wowhead.py's
# existing retry pattern for the same class of soft-block. Prefer the API's
# own `Retry-After` if it sends one; otherwise fall back to a schedule long
# enough for a 3 RPM cap (~20s/request) to clear.
_RETRY_BACKOFF = (20.0, 30.0, 45.0, 60.0, 60.0, 60.0)


class EmbeddingError(RuntimeError):
    """Raised when an embedding call fails (missing key, HTTP/API error)."""


def api_key() -> str | None:
    return os.environ.get("VOYAGE_API_KEY")


def available() -> bool:
    return bool(api_key())


def _require_key() -> str:
    key = api_key()
    if not key:
        raise EmbeddingError(
            "VOYAGE_API_KEY not set — get a free key at "
            "https://dashboard.voyageai.com/ (voyage-4 is free for the "
            "first 200M tokens/account)."
        )
    return key


def _post(key: str, batch: list[str], input_type: str) -> list[dict]:
    body = json.dumps({"input": batch, "model": MODEL,
                       "input_type": input_type}).encode("utf-8")
    req = urllib.request.Request(
        _URL, data=body, method="POST",
        headers={"Authorization": f"Bearer {key}",
                "Content-Type": "application/json"},
    )
    last: urllib.error.HTTPError | None = None
    for attempt, backoff in enumerate((0.0, *_RETRY_BACKOFF)):
        if attempt:
            wait = backoff
            if last is not None:
                retry_after = last.headers.get("Retry-After") if last.headers else None
                if retry_after:
                    try:
                        wait = max(wait, float(retry_after))
                    except ValueError:
                        pass
            time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))["data"]
        except urllib.error.HTTPError as exc:
            if exc.code != 429:
                detail = exc.read().decode("utf-8", "replace")[:300]
                raise EmbeddingError(f"Voyage API error {exc.code}: {detail}") from exc
            last = exc
        except urllib.error.URLError as exc:
            raise EmbeddingError(f"Voyage API unreachable: {exc.reason}") from exc
    detail = last.read().decode("utf-8", "replace")[:300] if last else "?"
    raise EmbeddingError(
        f"Voyage API rate-limited after {len(_RETRY_BACKOFF)} retries: {detail}")


def embed(texts: list[str], input_type: str = "document") -> list[list[float]]:
    """Embed `texts`, preserving order. `input_type` is `"document"` for
    knowledge-base content (the default) or `"query"` for a user's search
    text — Voyage encodes the two asymmetrically for better retrieval at no
    extra cost, so callers should set it correctly rather than always
    taking the default. Raises `EmbeddingError` on a missing key or API
    failure — callers decide whether that's fatal (the backfill script) or
    a "RAG unavailable" state (chat/search)."""
    if not texts:
        return []
    key = _require_key()
    out: list[list[float]] = []
    for i in range(0, len(texts), _BATCH_SIZE):
        batch = texts[i:i + _BATCH_SIZE]
        rows = _post(key, batch, input_type)
        for row in sorted(rows, key=lambda r: r["index"]):
            out.append(row["embedding"])
    return out


def embed_one(text: str, input_type: str = "document") -> list[float]:
    """Convenience for a single text (e.g. one chat query)."""
    return embed([text], input_type=input_type)[0]
