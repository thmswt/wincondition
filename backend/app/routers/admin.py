"""Admin area: invite-gated onboarding + basic user management (RBAC
groundwork — see backend/app/auth.py's `User.role`/`is_active`).

Every endpoint here is behind `Depends(auth.require_admin)` (cookie-only, no
API-key fallback — see that dependency's docstring). This is the only place
`role`/`is_active` get *changed*; every other router only ever reads them via
`auth.User`.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr

from .. import auth
from ..db import connection

router = APIRouter(prefix="/admin", tags=["admin"])


# --- invites -------------------------------------------------------------


class InviteCreateRequest(BaseModel):
    email: EmailStr
    role: auth.Role = "member"
    expiresInDays: int = 7


class InviteCreateResponse(BaseModel):
    id: str
    email: str
    role: str
    tokenPrefix: str
    # Raw token, shown once — mirrors ApiKeyCreateResponse.key. The frontend
    # builds the actual signup link from this + email + its own origin.
    token: str
    createdAt: str
    expiresAt: str


class InviteSummary(BaseModel):
    id: str
    email: str
    role: str
    tokenPrefix: str
    status: str  # "pending" | "redeemed" | "expired" | "revoked"
    createdByEmail: str | None
    createdAt: str
    expiresAt: str
    redeemedAt: str | None
    redeemedByEmail: str | None
    revokedAt: str | None


def _invite_status(redeemed_at, revoked_at, expires_at) -> str:
    """Computed at read time, not stored — so it can never go stale relative
    to `expires_at` passing."""
    if revoked_at is not None:
        return "revoked"
    if redeemed_at is not None:
        return "redeemed"
    if expires_at <= datetime.now(timezone.utc):
        return "expired"
    return "pending"


@router.post("/invites", status_code=201)
def create_invite(
    body: InviteCreateRequest, admin: auth.User = Depends(auth.require_admin)
) -> InviteCreateResponse:
    raw_token = auth.generate_invite_token()
    prefix = auth.key_prefix(raw_token)
    hashed = auth.hash_key(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(days=body.expiresInDays)

    with connection.connect() as conn, conn.cursor() as cur:
        # At most one live invite per email — no DB uniqueness constraint
        # (see plan: a duplicate pending invite isn't a correctness problem),
        # just auto-revoke any earlier live one so the list never shows two.
        cur.execute(
            """
            UPDATE invites SET revoked_at = now()
            WHERE lower(email) = lower(%s) AND redeemed_at IS NULL AND revoked_at IS NULL
            """,
            (body.email,),
        )
        cur.execute(
            """
            INSERT INTO invites (email, role, token_prefix, token_hash, created_by, expires_at)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, created_at
            """,
            (body.email, body.role, prefix, hashed, admin.id, expires_at),
        )
        invite_id, created_at = cur.fetchone()

    return InviteCreateResponse(
        id=str(invite_id), email=body.email, role=body.role,
        tokenPrefix=prefix, token=raw_token,
        createdAt=created_at.isoformat(), expiresAt=expires_at.isoformat(),
    )


@router.get("/invites")
def list_invites(admin: auth.User = Depends(auth.require_admin)) -> list[InviteSummary]:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT i.id, i.email, i.role, i.token_prefix, i.created_at, i.expires_at,
                   i.redeemed_at, i.revoked_at,
                   creator.email AS created_by_email,
                   redeemer.email AS redeemed_by_email
            FROM invites i
            JOIN users creator ON creator.id = i.created_by
            LEFT JOIN users redeemer ON redeemer.id = i.redeemed_by_user_id
            ORDER BY i.created_at DESC
            """
        )
        rows = cur.fetchall()

    out = []
    for r in rows:
        (invite_id, email, role, prefix, created_at, expires_at,
         redeemed_at, revoked_at, created_by_email, redeemed_by_email) = r
        out.append(InviteSummary(
            id=str(invite_id), email=email, role=role, tokenPrefix=prefix,
            status=_invite_status(redeemed_at, revoked_at, expires_at),
            createdByEmail=created_by_email,
            createdAt=created_at.isoformat(), expiresAt=expires_at.isoformat(),
            redeemedAt=redeemed_at.isoformat() if redeemed_at else None,
            redeemedByEmail=redeemed_by_email,
            revokedAt=revoked_at.isoformat() if revoked_at else None,
        ))
    return out


@router.delete("/invites/{invite_id}", status_code=204)
def revoke_invite(
    invite_id: str, admin: auth.User = Depends(auth.require_admin)
) -> Response:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE invites SET revoked_at = now()
            WHERE id = %s AND redeemed_at IS NULL AND revoked_at IS NULL
            """,
            (invite_id,),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="unknown invite")
    return Response(status_code=204)


# --- users -----------------------------------------------------------------


class AdminUserSummary(BaseModel):
    id: str
    email: str
    displayName: str | None
    role: str
    isActive: bool
    createdAt: str


class UpdateRoleRequest(BaseModel):
    role: auth.Role


class UpdateActiveRequest(BaseModel):
    isActive: bool


@router.get("/users")
def list_users(admin: auth.User = Depends(auth.require_admin)) -> list[AdminUserSummary]:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, email, display_name, role, is_active, created_at
            FROM users ORDER BY created_at ASC
            """
        )
        rows = cur.fetchall()
    return [
        AdminUserSummary(
            id=str(r[0]), email=r[1], displayName=r[2], role=r[3],
            isActive=r[4], createdAt=r[5].isoformat(),
        )
        for r in rows
    ]


@router.patch("/users/{user_id}/role", status_code=204)
def update_user_role(
    user_id: str, body: UpdateRoleRequest, admin: auth.User = Depends(auth.require_admin)
) -> Response:
    # An admin can't change their own role — no other admin could reverse a
    # self-demotion without direct DB access.
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="cannot change your own role")
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute("UPDATE users SET role = %s WHERE id = %s", (body.role, user_id))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="unknown user")
    return Response(status_code=204)


@router.patch("/users/{user_id}/active", status_code=204)
def update_user_active(
    user_id: str, body: UpdateActiveRequest, admin: auth.User = Depends(auth.require_admin)
) -> Response:
    # Same self-action guard as the role endpoint — can't lock yourself out.
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="cannot deactivate your own account")
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute("UPDATE users SET is_active = %s WHERE id = %s", (body.isActive, user_id))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="unknown user")
    return Response(status_code=204)
