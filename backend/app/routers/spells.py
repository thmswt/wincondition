"""Spell lookup endpoints — back the frontend's spell tooltips."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import spells_repo

router = APIRouter(prefix="/spells", tags=["spells"])


@router.get("")
def list_spells() -> list[dict]:
    """Compact tooltip records for the whole DB — the frontend builds id/name
    indexes from this once to render icons + Wowhead-style tooltips."""
    return spells_repo.all_tooltip_records()


@router.get("/uncurated")
def uncurated_spells() -> list[dict]:
    """Spells auto-imported from a live match but never reviewed for
    classification (curated=False) - the Settings page's monitoring list."""
    return spells_repo.uncurated_records()


@router.get("/by-id/{spell_id}")
def spell_by_id(spell_id: int) -> dict:
    rec = spells_repo.by_id(spell_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"no spell id {spell_id}")
    return rec


@router.get("/by-name/{name}")
def spell_by_name(name: str) -> dict:
    rec = spells_repo.by_name(name)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"no spell '{name}'")
    return rec
