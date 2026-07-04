"""Class/spec lookups — backs class presentation + the Class & Talent Guides picker."""

from __future__ import annotations

from fastapi import APIRouter

from .. import classes_repo

router = APIRouter(prefix="/classes", tags=["classes"])


@router.get("")
def list_classes() -> dict:
    """Every class (with its specs), plus the comp-ordering used to build
    stable comp-letter codes. The frontend builds its class/spec index from
    this once, same as it does for /spells."""
    return {"compOrder": classes_repo.comp_order(), "classes": classes_repo.all_classes()}
