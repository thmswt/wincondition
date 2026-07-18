"""Runtime-editable app settings API — see `backend/app/settings.py`.

Currently a single field (the ArenaAnalytics SavedVariables path), shaped as
a small dict rather than a one-off endpoint so more settings can be added
here later without a breaking API change.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import settings as settings_mod

router = APIRouter(prefix="/settings", tags=["settings"])


class SettingsPayload(BaseModel):
    # None clears the setting (falls back to WINCONDITION_ARENA_ANALYTICS_PATH
    # if that env var happens to be set, else the feature is simply off).
    arenaAnalyticsPath: str | None = None


def _serialize() -> dict:
    path = settings_mod.arena_analytics_path()
    return {"arenaAnalyticsPath": str(path) if path else None}


@router.get("")
def get_settings() -> dict:
    return _serialize()


@router.put("")
def update_settings(body: SettingsPayload) -> dict:
    """Validates the ArenaAnalytics path exists before saving it — a typo'd
    path would otherwise silently disable enrichment (analyzer/arena_
    analytics.py's parse failure is caught and logged, not raised, per
    ingest.py's "never blocks ingestion" design)."""
    raw = body.arenaAnalyticsPath.strip() if body.arenaAnalyticsPath else None
    if raw and not Path(raw).is_file():
        raise HTTPException(status_code=400, detail=f"file not found: {raw}")
    settings_mod.set("arenaAnalyticsPath", raw)
    return _serialize()
