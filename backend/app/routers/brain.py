"""Brain — matchup guides knowledge base (Phase 2).

CRUD over curated TBC matchup guides (`app.brain`). `/search` is real
semantic retrieval (`app.rag.search`) over every embedded `kb_documents` row
(matchup guides, principles, class guides, mistakes, comp archetypes) —
requires `VOYAGE_API_KEY` + `db/embed_kb.py` to have run; returns an empty,
clearly-flagged result set otherwise rather than erroring.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from .. import brain, classguides, mistake_taxonomy, principles, rag

router = APIRouter(prefix="/brain", tags=["brain"])


class GuideInput(BaseModel):
    bracket: str = "2v2"
    friendlyComp: str = "ANY"
    enemyComp: str = ""
    title: str | None = None
    difficulty: str | None = None
    winCondition: str | None = None
    killOrder: list[str] = []
    dangers: list[str] = []
    opener: list[str] = []
    notes: list[str] = []


@router.get("/guides")
def list_guides(bracket: str | None = None, friendly: str | None = None,
                enemy: str | None = None) -> list[dict]:
    """Matchup guides, optionally filtered by bracket / friendly / enemy comp."""
    return brain.list_guides(bracket, friendly, enemy)


@router.post("/guides", status_code=201)
def create_guide(body: GuideInput) -> dict:
    return brain.create_guide(body.model_dump())


@router.get("/guides/{guide_id}")
def get_guide(guide_id: str) -> dict:
    try:
        return brain.get_guide(guide_id)
    except brain.GuideNotFound:
        raise HTTPException(status_code=404, detail=f"no guide '{guide_id}'")


@router.put("/guides/{guide_id}")
def update_guide(guide_id: str, body: GuideInput) -> dict:
    try:
        return brain.update_guide(guide_id, body.model_dump())
    except brain.GuideNotFound:
        raise HTTPException(status_code=404, detail=f"no guide '{guide_id}'")


@router.delete("/guides/{guide_id}", status_code=204)
def delete_guide(guide_id: str) -> Response:
    try:
        brain.delete_guide(guide_id)
    except brain.GuideNotFound:
        raise HTTPException(status_code=404, detail=f"no guide '{guide_id}'")
    return Response(status_code=204)


@router.get("/search")
def search(q: str = "", doc_type: str | None = None,
           bracket: str | None = None, k: int = 6) -> dict:
    """Semantic retrieval over the embedded knowledge base."""
    if not rag.available():
        return {"query": q, "results": [], "available": False,
                "note": "VOYAGE_API_KEY not set — see .env.example."}
    return {"query": q, "results": rag.search(q, k=k, doc_type=doc_type,
                                              bracket=bracket),
            "available": True}


# --- Class & Talent Guides -------------------------------------------------

@router.get("/classes")
def list_classes() -> list[dict]:
    """Classes with an available guide, each with its spec(s) — feeds the
    class-then-spec picker."""
    return classguides.list_classes()


@router.get("/classes/{cls}/{spec}")
def get_class_guide(cls: str, spec: str) -> dict:
    try:
        return classguides.get_guide(cls, spec)
    except classguides.GuideNotFound:
        raise HTTPException(status_code=404, detail=f"no guide '{spec} {cls}'")


# --- Arena Principles -------------------------------------------------------

@router.get("/principles")
def get_principles() -> dict:
    """Core TBC arena concepts — a single curated knowledge document."""
    return principles.get_principles()


# --- Common Mistakes --------------------------------------------------------

@router.get("/mistakes")
def get_mistake_taxonomy() -> dict:
    """Canonical TBC arena mistake taxonomy — a single curated knowledge
    document (distinct from a match's own detected mistakes, GET
    /matches/{id}/mistakes)."""
    return mistake_taxonomy.get_mistakes()
