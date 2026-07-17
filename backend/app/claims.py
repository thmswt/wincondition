"""In-process character-claim session tracking (Phase A) — same shape as
`jobs.py`'s in-memory job registry (process-local dict, single-worker
dev/demo deployment; a real deployment would need a shared store, same
caveat jobs.py already documents).

A claim session is short-lived: the desktop watcher starts one
(`POST /characters/claims`), tails the user's own live combat log for a
COMBATLOG_OBJECT_AFFILIATION_MINE-flagged player event (see
`client/src/main/watcher/claim.ts`), and confirms it
(`POST /characters/claims/{id}/confirm`) before the session expires.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

CLAIM_TTL_SECONDS = 180.0


class ClaimStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    EXPIRED = "expired"


@dataclass
class ClaimSession:
    id: str
    user_id: str
    status: ClaimStatus = ClaimStatus.PENDING
    created_at: float = field(default_factory=time.time)
    character: dict | None = None  # set on confirm()

    def effective_status(self) -> ClaimStatus:
        """PENDING sessions expire lazily (no background sweep needed) -
        confirmed ones never do, so a slow poll right after confirmation
        can't race a session into looking expired."""
        if self.status == ClaimStatus.PENDING and self._expired():
            return ClaimStatus.EXPIRED
        return self.status

    def _expired(self) -> bool:
        return time.time() - self.created_at > CLAIM_TTL_SECONDS

    def as_dict(self) -> dict:
        return {
            "claimId": self.id,
            "status": self.effective_status().value,
            "expiresAt": _iso(self.created_at + CLAIM_TTL_SECONDS),
            "character": self.character,
        }


def _iso(epoch_seconds: float) -> str:
    return datetime.fromtimestamp(epoch_seconds, tz=timezone.utc).isoformat()


_SESSIONS: dict[str, ClaimSession] = {}
_LOCK = threading.Lock()


def create(claim_id: str, user_id: str) -> ClaimSession:
    session = ClaimSession(id=claim_id, user_id=user_id)
    with _LOCK:
        _SESSIONS[claim_id] = session
    return session


def get(claim_id: str) -> ClaimSession | None:
    with _LOCK:
        return _SESSIONS.get(claim_id)


def confirm(claim_id: str, character: dict) -> ClaimSession | None:
    """Marks a still-pending session confirmed with the detected character.
    Returns None if the session doesn't exist; the caller is responsible for
    rejecting an already-expired/already-confirmed session before calling
    this (see routers/characters.py)."""
    with _LOCK:
        session = _SESSIONS.get(claim_id)
        if session is None:
            return None
        session.status = ClaimStatus.CONFIRMED
        session.character = character
        return session
