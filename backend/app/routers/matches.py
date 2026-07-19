"""Match endpoints — the core of the Phase 1 API.

Serves the ARF document (and sectioned views of it) that the React app renders.
ARF is passed through largely untyped on purpose: it's a versioned, evolving
contract (the frontend reads `version` and degrades gracefully), so pinning
every nested field in Pydantic would be brittle churn. We type the *summary*
(list view) and the upload/job responses, where stability matters.
"""

from __future__ import annotations

import uuid

from fastapi import (APIRouter, BackgroundTasks, Depends, HTTPException,
                      Query, Response, UploadFile)
from pydantic import BaseModel

from .. import (analysis, auth, brain, chat, coach, config, embeddings, ingest,
                jobs, observability, rag, store)

router = APIRouter(prefix="/matches", tags=["matches"])


def _require_match(match_id: str, user_id: str) -> dict:
    if not store.valid_id(match_id):
        raise HTTPException(status_code=400, detail="invalid match id")
    try:
        return store.load_arf(match_id, user_id)
    except store.MatchNotFound:
        raise HTTPException(status_code=404, detail=f"no match '{match_id}'")


@router.get("")
def list_matches(
    limit: int | None = Query(None, ge=1),
    user: auth.User = Depends(auth.get_current_user),
) -> list[dict]:
    """Match summaries (metadata only) for Dashboard / History views.

    One batched query (Postgres) / one file-list pass, not one summary()
    round trip per match — see store_pg.list_summaries()'s docstring.
    `limit` caps how many summaries come back at all (e.g. `?limit=6` for
    "recent matches"); omit it for the full list (Matches.tsx's history
    page, which paginates/filters client-side over everything).
    """
    return store.list_summaries(user.id, limit=limit)


@router.post("", status_code=202)
async def upload_match(
    file: UploadFile, background: BackgroundTasks,
    arena_analytics: UploadFile | None = None,
    user: auth.User = Depends(auth.get_current_user),
) -> dict:
    """Upload a raw WoWCombatLog.txt; analysis runs in the background.

    The log may contain multiple arena matches — each is segmented and ingested
    separately. Returns 202 + a job id; poll GET /matches/jobs/{jobId} until done
    to get `matchIds`, then fetch each GET /matches/{id}.

    `arena_analytics` is an optional second file: the desktop client's local
    ArenaAnalytics addon SavedVariables snapshot (faction/race/rated-or-
    skirmish/MMR/rating — see analyzer/arena_analytics.py), sent alongside
    every upload since the client is the only thing with filesystem access
    to it. Cached per-user (always overwritten by the latest upload, read
    fresh by every ingest job — see config.arena_analytics_upload_path and
    ingest.py's `_enrich_from_arena_analytics`); this request doesn't wait
    on the ingest job that uses it, so it's saved synchronously here, before
    the background task is even queued.

    The addon only rewrites its SavedVariables file on an in-game `/reload`
    or exit, never per-match - so a match uploaded mid-session always gets
    ingested against a stale snapshot and stays unenriched. When this
    upload's snapshot bytes differ from what we had cached for this user
    (i.e. the addon just flushed), that's the signal to catch up: a
    background pass re-attempts enrichment on this user's other
    still-unenriched matches using the fresh file (see
    ingest.backfill_arena_analytics). An unchanged snapshot (the common
    case mid-session) skips this - nothing new to correlate against yet.
    """
    job_id = uuid.uuid4().hex[:12]
    log_path = config.UPLOAD_DIR / f"upload-{job_id}.txt"
    data = await file.read()
    log_path.write_bytes(data)

    if arena_analytics is not None:
        aa_data = await arena_analytics.read()
        if aa_data:
            aa_path = config.arena_analytics_upload_path(user.id)
            previous = aa_path.read_bytes() if aa_path.is_file() else None
            aa_path.write_bytes(aa_data)
            if aa_data != previous:
                background.add_task(ingest.backfill_arena_analytics, user.id, aa_path)

    jobs.create(job_id, user.id)
    background.add_task(jobs.run, job_id, str(log_path))
    return {"jobId": job_id, "status": "pending"}


@router.get("/jobs/{job_id}")
def job_status(
    job_id: str, user: auth.User = Depends(auth.get_current_user)
) -> dict:
    """Poll an ingestion job. 404 once the process restarts (in-memory store),
    or if the job belongs to a different user (existence hidden, same as a
    match id)."""
    job = jobs.get(job_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="unknown job")
    return job.as_dict()


@router.get("/{match_id}")
def get_match(
    match_id: str, user: auth.User = Depends(auth.get_current_user)
) -> dict:
    """Full ARF document, plus the user's review flag/notes annotation."""
    doc = _require_match(match_id, user.id)
    return {**doc, "annotation": store.load_annotation(match_id, user.id)}


class AnnotationUpdate(BaseModel):
    """Partial update — an omitted field keeps its current value."""

    flagged: bool | None = None
    notes: str | None = None


@router.patch("/{match_id}")
def update_annotation(
    match_id: str, body: AnnotationUpdate,
    user: auth.User = Depends(auth.get_current_user),
) -> dict:
    """Set the review flag and/or coaching notes for a match (not ARF data —
    preserved across re-ingest of the same match)."""
    if not store.valid_id(match_id):
        raise HTTPException(status_code=400, detail="invalid match id")
    try:
        return store.save_annotation(match_id, user.id, body.flagged, body.notes)
    except store.MatchNotFound:
        raise HTTPException(status_code=404, detail=f"no match '{match_id}'")


@router.delete("/{match_id}", status_code=204)
def delete_match(
    match_id: str, user: auth.User = Depends(auth.get_current_user)
) -> Response:
    """Remove a match from every backing table/file. 404 if it doesn't exist.

    Returns a bodyless 204 — a Response return type tells FastAPI not to declare
    a response body (which a 204 must not have).
    """
    if not store.valid_id(match_id):
        raise HTTPException(status_code=400, detail="invalid match id")
    try:
        store.delete(match_id, user.id)
    except store.MatchNotFound:
        raise HTTPException(status_code=404, detail=f"no match '{match_id}'")
    return Response(status_code=204)


@router.get("/{match_id}/replay")
def get_replay(
    match_id: str,
    from_: float | None = Query(None, alias="from", ge=0,
                                 description="ARF seconds from gate-open"),
    to: float | None = Query(None, ge=0, description="ARF seconds from gate-open"),
    user: auth.User = Depends(auth.get_current_user),
) -> dict:
    """Everything the Replay scrubber needs: snapshots, events, timelines.

    Optional `?from=&to=` windows the three time-series sections to that ARF
    time range (ARCHITECTURE.md's Phase 2 "range queries backed by Timescale").
    On the Postgres backend this is a SQL range on the hypertables' t_ms
    partition key, not a full load - scrubbing a slice of a long match doesn't
    pull every row. Omit both for the full match (unchanged default behavior).
    """
    if not store.valid_id(match_id):
        raise HTTPException(status_code=400, detail="invalid match id")
    if from_ is not None and to is not None and from_ > to:
        raise HTTPException(status_code=400, detail="'from' must be <= 'to'")
    try:
        return store.load_replay(match_id, user.id, from_, to)
    except store.MatchNotFound:
        raise HTTPException(status_code=404, detail=f"no match '{match_id}'")


@router.get("/{match_id}/mistakes")
def get_mistakes(
    match_id: str, user: auth.User = Depends(auth.get_current_user)
) -> list[dict]:
    """Detected mistakes (severity/confidence/evidence)."""
    return _require_match(match_id, user.id).get("mistakes", [])


@router.get("/{match_id}/statistics")
def get_statistics(
    match_id: str, user: auth.User = Depends(auth.get_current_user)
) -> dict:
    """Stage-5 tallies for the Overview tab."""
    return _require_match(match_id, user.id).get("statistics", {})


def _ctx_with_matchup_knowledge(ctx: dict, doc: dict) -> dict:
    """Inject the current comp matchup guide (if any) into a stored coaching
    context at render time, so edits to a guide in the Brain apply to a
    match's prompt without re-ingesting the log."""
    if not ctx:
        return ctx
    meta = doc.get("metadata", {})
    knowledge = brain.matchup_knowledge_for(
        meta.get("bracket"), meta.get("friendlyComp"), meta.get("enemyComp"))
    return {**ctx, "matchupKnowledge": knowledge}


@router.get("/{match_id}/coaching")
def get_coaching(
    match_id: str, user: auth.User = Depends(auth.get_current_user)
) -> dict:
    """AI Coaching payload: structured context, the Stage-6 prompt, and the
    cached report if one has been generated. Generation is on-demand via POST.

    `matchupKnowledge` carries the curated Brain guide for this match's comp
    matchup when one exists (exact-match lookup); embedding-based semantic
    retrieval is still deferred.
    """
    doc = _require_match(match_id, user.id)
    ctx = _ctx_with_matchup_knowledge(doc.get("coachingContext", {}), doc)
    report = store.load_report(match_id, user.id)
    # Build the prompt from the stored context so prompt/guide edits apply to
    # existing matches; fall back to the saved prompt text for legacy docs
    # without context.
    prompt = analysis.build_prompt(ctx) if ctx else store.load_prompt(match_id, user.id)
    return {
        "matchId": match_id,
        "context": ctx,
        "prompt": prompt,
        "matchupKnowledge": ctx.get("matchupKnowledge"),
        "report": report,
        "generated": report is not None,
        "llmAvailable": coach.available(),
        "model": coach.default_model(),
    }


@router.post("/{match_id}/coaching")
def generate_coaching(
    match_id: str, force: bool = False,
    user: auth.User = Depends(auth.get_current_user),
) -> dict:
    """Generate (and cache) the coaching report via Claude. Cached unless force.

    The model never sees the raw log — only the Stage-6 prompt the analyzer
    built. Synchronous: FastAPI runs this in a threadpool so a slow model call
    doesn't block the event loop. (A task queue is a separate Phase 2 item.)
    """
    doc = _require_match(match_id, user.id)  # 404 if the match doesn't exist

    if not force:
        cached = store.load_report(match_id, user.id)
        if cached is not None:
            return {"matchId": match_id, "report": cached,
                    "generated": True, "cached": True}

    ctx = _ctx_with_matchup_knowledge(doc.get("coachingContext") or {}, doc)
    prompt = analysis.build_prompt(ctx) if ctx else store.load_prompt(match_id, user.id)
    if not prompt:
        raise HTTPException(status_code=409,
                            detail="no coaching context for this match")
    meta = doc.get("metadata", {})
    with observability.trace(
        "coaching_report",
        metadata={"matchId": match_id, "bracket": meta.get("bracket"),
                 "friendlyComp": meta.get("friendlyComp"),
                 "enemyComp": meta.get("enemyComp")},
    ):
        with observability.generation(
            "generate", model=coach.default_model(), input=prompt
        ) as gen:
            try:
                report = coach.generate(prompt)
            except coach.CoachError as exc:
                gen.update(level="ERROR", status_message=str(exc))
                raise HTTPException(status_code=502, detail=str(exc))
            gen.update(output=report["text"], usage_details=report.get("usage"),
                      cost_details={"total": report["costUsd"]} if report.get("costUsd") else None)

    store.save_report(match_id, user.id, report)
    return {"matchId": match_id, "report": report,
            "generated": True, "cached": False}


class ChatMessageInput(BaseModel):
    message: str
    # Replay timestamp (ARF seconds from gate-open) this question was asked
    # from, e.g. via Replay's "Ask AI about …" button — None for a regular
    # whole-match question.
    atSeconds: float | None = None


@router.get("/{match_id}/chat")
def get_chat(
    match_id: str, user: auth.User = Depends(auth.get_current_user)
) -> dict:
    """Coach Chat history for this match, plus availability. Chat needs
    `WINCONDITION_STORAGE=postgres` (RAG requires pgvector - no file-mode
    fallback, unlike the rest of this API) and `VOYAGE_API_KEY`
    (`backend/app/chat.py: available()`)."""
    _require_match(match_id, user.id)  # 404 if absent/not yours - match_chat_messages
                                        # carries no user_id column of its own
    if not chat.available():
        return {"available": False, "messages": []}
    return {"available": True, "messages": chat.history(match_id)}


@router.post("/{match_id}/chat")
def post_chat(
    match_id: str, body: ChatMessageInput,
    user: auth.User = Depends(auth.get_current_user),
) -> dict:
    """Ask Coach Chat a question about this match.

    Grounds the answer in the match's own `coachingContext` (the same
    deterministic data the full report uses — never invented) plus semantic
    retrieval over the Brain knowledge base (`rag.search`) for
    general-knowledge questions ("best WLD opener"). Only persists the
    turn once generation actually succeeds, mirroring
    `generate_coaching()`'s cache-on-success behavior above — an unanswered
    question never sits in history as an orphan.

    When `atSeconds` is set (asked from a specific Replay moment), the
    question is additionally grounded in a ±30s window of raw arena events/
    casts around that timestamp, and MATCH DATA is narrowed to what had
    already happened by then — see `chat.context_up_to()` and
    CHAT_PROMPT_TEMPLATE.md's MOMENT_CONTEXT section. Reuses
    `store.load_replay()`, the exact same windowing the Replay scrubber's
    `?from=&to=` uses (GET /matches/{id}/replay above), not a new query.

    A question naming a class outside this match's roster (e.g. "strategies
    against Shaman Paladin" while viewing an RD-vs-MP match) never reaches
    `rag.search()`/`coach.generate()` at all — `chat.off_topic_classes()`
    short-circuits to a canned, match-aware reply instead, since neither the
    match's `coachingContext` nor its `matchupKnowledge` can ground an
    answer to a different matchup.
    """
    if not chat.available():
        raise HTTPException(
            status_code=503,
            detail="chat unavailable — needs WINCONDITION_STORAGE=postgres "
                   "and VOYAGE_API_KEY")
    doc = _require_match(match_id, user.id)  # 404 if the match doesn't exist
    message = (body.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="empty message")

    # Reject a question naming a class outside this match's roster (e.g.
    # "strategies against Shaman Paladin" while viewing an RD-vs-MP match)
    # before doing any of the expensive work below — rag.search()/
    # coach.generate() can't ground an answer to a different matchup anyway.
    roster = {p["class"] for p in doc.get("metadata", {}).get("players", [])
             if p.get("class")}
    off_topic = chat.off_topic_classes(message, roster)
    if off_topic:
        with observability.trace(
            "coach_chat", session_id=match_id,
            metadata={"matchId": match_id, "offTopic": True,
                     "mentionedClasses": sorted(off_topic)},
        ):
            pass  # short-circuited — no retrieval/generation to trace, but
                  # still logged so you can see how often this fires
        reply_text = chat.off_topic_reply(off_topic, roster, doc.get("metadata", {}))
        chat.append(match_id, "user", message, at_seconds=body.atSeconds)
        reply = chat.append(match_id, "assistant", reply_text)
        return {"matchId": match_id, "reply": reply, "sources": []}

    ctx = _ctx_with_matchup_knowledge(doc.get("coachingContext") or {}, doc)
    moment = None
    if body.atSeconds is not None:
        at = max(0.0, body.atSeconds)
        window = store.load_replay(match_id, user.id, max(0.0, at - 30), at + 30)
        moment = {
            "t": at,
            "clock": f"{int(at) // 60}:{int(at) % 60:02d}",
            "windowSeconds": 30,
            "nearbyArenaEvents": window["arenaEvents"],
            "nearbyCasts": window["castTimeline"],
        }
        ctx = chat.context_up_to(ctx, at)

    prior = chat.history(match_id)
    with observability.trace(
        "coach_chat", session_id=match_id,
        metadata={"matchId": match_id, "atSeconds": body.atSeconds},
    ):
        with observability.span(
            "retrieval", as_type="retriever", input=message
        ) as retrieval_span:
            try:
                retrieved = rag.search(message, k=6)
            except embeddings.EmbeddingError as exc:
                retrieval_span.update(level="ERROR", status_message=str(exc))
                raise HTTPException(status_code=502,
                                    detail=f"retrieval failed: {exc}")
            retrieval_span.update(output=[d["title"] for d in retrieved])

        prompt = chat.render_prompt(ctx, retrieved, prior, message, moment=moment)
        with observability.generation(
            "generate", model=coach.default_model(), input=prompt
        ) as gen:
            try:
                result = coach.generate(prompt)
            except coach.CoachError as exc:
                gen.update(level="ERROR", status_message=str(exc))
                raise HTTPException(status_code=502, detail=str(exc))
            gen.update(output=result["text"], usage_details=result.get("usage"),
                      cost_details={"total": result["costUsd"]} if result.get("costUsd") else None)

    chat.append(match_id, "user", message, at_seconds=body.atSeconds)
    reply = chat.append(match_id, "assistant", result["text"], sources=retrieved)
    return {"matchId": match_id, "reply": reply, "sources": retrieved}
