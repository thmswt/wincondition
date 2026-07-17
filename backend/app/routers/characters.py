"""Character ownership claims + the claimed-character list (Phase A).

Claiming itself only ever happens from the desktop watcher client — it's the
only thing that can observe a COMBATLOG_OBJECT_AFFILIATION_MINE-flagged
combat-log line live (see client/src/main/watcher/claim.ts and
docs/history/remote_client_architecture.md). This router accepts the result
of that detection and owns `claimed_characters`; GET/active/DELETE are also
used by the web app (Settings' claimed-characters panel, Sidebar's character
switcher).

Replaces the old free-text `users.display_name`-as-character-name heuristic
(backend/app/comps.py: player_profile) — see that module for the GUID-exact
matching that now reads from `claimed_characters` instead.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .. import auth, claims
from ..db import connection

router = APIRouter(prefix="/characters", tags=["characters"])


# --- schemas ---------------------------------------------------------------


class ClaimSessionResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    claimId: str
    status: str
    expiresAt: str
    character: "ClaimedCharacterResponse | None" = None


class ClaimConfirmRequest(BaseModel):
    guid: str
    name: str


class ClaimedCharacterResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    guid: str
    name: str
    class_: str | None = Field(default=None, alias="class")
    realm: str | None
    claimedAt: str
    isActive: bool


class SetActiveRequest(BaseModel):
    characterId: str


# --- helpers -----------------------------------------------------------

_CHARACTER_QUERY = """
    SELECT cc.id, cc.player_guid, p.name, p.class, cc.claimed_at,
           (SELECT mp.server FROM match_players mp
              JOIN matches m ON m.id = mp.match_id
             WHERE mp.player_guid = cc.player_guid AND mp.server IS NOT NULL
             ORDER BY m.ingested_at DESC LIMIT 1) AS realm,
           (cc.id = u.active_claimed_character_id) AS is_active
      FROM claimed_characters cc
      JOIN players p ON p.guid = cc.player_guid
      JOIN users u ON u.id = cc.user_id
     WHERE cc.user_id = %s
"""


def _load_character(character_id: str, user_id: str) -> ClaimedCharacterResponse | None:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(_CHARACTER_QUERY + " AND cc.id = %s", (user_id, character_id))
        row = cur.fetchone()
    return _row_to_response(row) if row else None


def _row_to_response(row: tuple) -> ClaimedCharacterResponse:
    char_id, guid, name, cls, claimed_at, realm, is_active = row
    return ClaimedCharacterResponse(
        id=str(char_id), guid=guid, name=name, class_=cls, realm=realm,
        claimedAt=claimed_at.isoformat(), isActive=bool(is_active),
    )


# --- claim sessions ----------------------------------------------------


@router.post("/claims", status_code=201)
def start_claim(user: auth.User = Depends(auth.get_current_user)) -> ClaimSessionResponse:
    session = claims.create(str(uuid.uuid4()), user.id)
    return ClaimSessionResponse(**session.as_dict())


@router.get("/claims/{claim_id}")
def get_claim(
    claim_id: str, user: auth.User = Depends(auth.get_current_user)
) -> ClaimSessionResponse:
    session = claims.get(claim_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status_code=404, detail="unknown claim session")
    return ClaimSessionResponse(**session.as_dict())


@router.post("/claims/{claim_id}/confirm")
def confirm_claim(
    claim_id: str, body: ClaimConfirmRequest,
    user: auth.User = Depends(auth.get_current_user),
) -> ClaimSessionResponse:
    session = claims.get(claim_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status_code=404, detail="unknown claim session")

    status = session.effective_status()
    if status.value == "expired":
        raise HTTPException(status_code=410, detail="claim session expired — start a new one")
    if status.value == "confirmed":
        # Idempotent replay (e.g. a retried request) is fine as long as it's
        # the same character; a second, different GUID on an already-settled
        # session is a client bug, not something to silently overwrite.
        if session.character and session.character["guid"] != body.guid:
            raise HTTPException(status_code=409, detail="claim session already confirmed for a different character")
        return ClaimSessionResponse(**session.as_dict())

    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO players (guid, name) VALUES (%s, %s)
            ON CONFLICT (guid) DO UPDATE SET name = EXCLUDED.name, last_seen = now()
            """,
            (body.guid, body.name),
        )
        cur.execute("SELECT user_id FROM claimed_characters WHERE player_guid = %s", (body.guid,))
        existing = cur.fetchone()
        if existing is not None and str(existing[0]) != user.id:
            raise HTTPException(status_code=409, detail="this character is already claimed by another account")

        if existing is None:
            cur.execute(
                "INSERT INTO claimed_characters (user_id, player_guid) VALUES (%s, %s) RETURNING id",
                (user.id, body.guid),
            )
            character_id = str(cur.fetchone()[0])
            # First claimed character becomes the active one automatically.
            cur.execute(
                """
                UPDATE users SET active_claimed_character_id = %s
                 WHERE id = %s AND active_claimed_character_id IS NULL
                """,
                (character_id, user.id),
            )
        else:
            cur.execute(
                "SELECT id FROM claimed_characters WHERE player_guid = %s", (body.guid,)
            )
            character_id = str(cur.fetchone()[0])

    character = _load_character(character_id, user.id)
    updated = claims.confirm(claim_id, character.model_dump(by_alias=True) if character else None)
    if updated is None:
        raise HTTPException(status_code=404, detail="unknown claim session")
    return ClaimSessionResponse(**updated.as_dict())


# --- claimed characters -------------------------------------------------


@router.get("")
def list_characters(
    user: auth.User = Depends(auth.get_current_user),
) -> list[ClaimedCharacterResponse]:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(_CHARACTER_QUERY + " ORDER BY cc.claimed_at ASC", (user.id,))
        rows = cur.fetchall()
    return [_row_to_response(r) for r in rows]


@router.post("/active", status_code=204)
def set_active_character(
    body: SetActiveRequest, user: auth.User = Depends(auth.get_current_user)
):
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM claimed_characters WHERE id = %s AND user_id = %s",
            (body.characterId, user.id),
        )
        if cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="unknown claimed character")
        cur.execute(
            "UPDATE users SET active_claimed_character_id = %s WHERE id = %s",
            (body.characterId, user.id),
        )


@router.delete("/{character_id}", status_code=204)
def unclaim_character(
    character_id: str, user: auth.User = Depends(auth.get_current_user)
):
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM claimed_characters WHERE id = %s AND user_id = %s",
            (character_id, user.id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="unknown claimed character")
