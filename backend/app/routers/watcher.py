"""Watcher control + status endpoints.

Drives the live combat-log watcher (`app.watcher`) the UI shows beside the upload
button: start/stop and a polled status (offline / online / recording). Ingested
matches appear through the same `/matches` endpoints as uploads.
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from ..watcher import watcher

router = APIRouter(prefix="/watcher", tags=["watcher"])


class StartRequest(BaseModel):
    # Replay the current log from its top instead of tailing only new lines.
    # Handy to ingest a match that's already in the file (e.g. for testing).
    fromStart: bool = False


@router.get("/status")
def status() -> dict:
    """Current watcher state for the UI badge (polled)."""
    return watcher.status()


@router.post("/start")
def start(req: StartRequest | None = None) -> dict:
    """Start watching the WoW log directory."""
    return watcher.start(from_start=bool(req and req.fromStart))


@router.post("/stop")
def stop() -> dict:
    """Stop the watcher."""
    return watcher.stop()
