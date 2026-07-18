"""Web login + API-key management endpoints (Phase A).

Signup/login issue the web-session cookie (see `backend/app/auth.py`); the
api-keys endpoints are session-only (`get_current_web_user`, no Bearer
fallback) so an API key can never mint or revoke other API keys.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, field_validator

from .. import auth
from ..db import connection

router = APIRouter(prefix="/auth", tags=["auth"])

_COOKIE_KWARGS = dict(
    httponly=True,
    samesite="lax",
    secure=False,  # dev-only (http://localhost has no TLS) - Phase B must flip this
    max_age=int(auth.SESSION_TTL.total_seconds()),
    path="/",
)


def _validate_password_length(v: str) -> str:
    if len(v) < 8:
        raise ValueError("password must be at least 8 characters")
    return v


class SignupRequest(BaseModel):
    email: EmailStr
    password: str
    # Required - registration is invite-only (see signup() below). Not an
    # EmailStr/typed secret on purpose: it's opaque, hashed the same way as
    # an API key, never round-tripped anywhere else.
    inviteToken: str
    displayName: str | None = None

    @field_validator("password")
    @classmethod
    def _min_length(cls, v: str) -> str:
        return _validate_password_length(v)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class MeResponse(BaseModel):
    id: str
    email: str
    # A plain cosmetic nickname now - no longer used to infer a WoW
    # character (see GET /characters for the real, claimed-character-backed
    # identity: class icon, realm, etc. come from there instead).
    displayName: str | None
    role: str


def _me(user: auth.User) -> MeResponse:
    return MeResponse(
        id=user.id, email=user.email, displayName=user.display_name, role=user.role
    )


def _set_session_cookie(response: Response, user: auth.User) -> None:
    token = auth.create_session_token(user.id, user.email)
    response.set_cookie(auth.SESSION_COOKIE_NAME, token, **_COOKIE_KWARGS)


@router.post("/signup", status_code=201)
def signup(body: SignupRequest, response: Response) -> MeResponse:
    """Invite-only: `inviteToken` must resolve to a live (not revoked/
    redeemed/expired) invite bound to `body.email`. Every failure mode
    collapses into one generic 400 - same reasoning `login()`'s "invalid
    email or password" already uses - distinguishing "expired" from "wrong
    email" from "already used" would let someone enumerate which emails have
    been invited. The invite lookup uses FOR UPDATE so two concurrent
    signups can never both redeem the same token; the whole thing (invite
    check + user insert + invite redemption) is one transaction."""
    invalid_invite = HTTPException(status_code=400, detail="invalid or expired invite")
    invite_hash = auth.hash_key(body.inviteToken)

    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, email, role, expires_at, redeemed_at, revoked_at
            FROM invites WHERE token_hash = %s FOR UPDATE
            """,
            (invite_hash,),
        )
        invite = cur.fetchone()
        if invite is None:
            raise invalid_invite
        invite_id, invite_email, invite_role, expires_at, redeemed_at, revoked_at = invite
        if revoked_at is not None or redeemed_at is not None:
            raise invalid_invite
        if expires_at <= datetime.now(timezone.utc):
            raise invalid_invite
        if invite_email.lower() != body.email.lower():
            raise invalid_invite

        cur.execute("SELECT 1 FROM users WHERE email = %s", (body.email,))
        if cur.fetchone() is not None:
            raise HTTPException(status_code=409, detail="email already registered")

        password_hash = auth.hash_password(body.password)
        cur.execute(
            """
            INSERT INTO users (email, password_hash, display_name, role)
            VALUES (%s, %s, %s, %s) RETURNING id
            """,
            (body.email, password_hash, body.displayName, invite_role),
        )
        user_id = str(cur.fetchone()[0])
        cur.execute(
            "UPDATE invites SET redeemed_at = now(), redeemed_by_user_id = %s WHERE id = %s",
            (user_id, invite_id),
        )

    user = auth.User(
        id=user_id, email=body.email, display_name=body.displayName,
        role=invite_role, is_active=True,
    )
    _set_session_cookie(response, user)
    return _me(user)


@router.post("/login")
def login(body: LoginRequest, response: Response) -> MeResponse:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, email, password_hash, display_name, role, is_active
            FROM users WHERE email = %s
            """,
            (body.email,),
        )
        row = cur.fetchone()

    invalid = HTTPException(status_code=401, detail="invalid email or password")
    if row is None:
        raise invalid
    user_id, email, password_hash, display_name, role, is_active = row
    if not auth.verify_password(body.password, password_hash):
        raise invalid
    # Same generic error as a wrong password - a deactivated account
    # shouldn't be distinguishable from "doesn't exist" to the client either.
    if not is_active:
        raise invalid

    user = auth.User(
        id=str(user_id), email=email, display_name=display_name,
        role=role, is_active=is_active,
    )
    _set_session_cookie(response, user)
    return _me(user)


@router.post("/logout", status_code=204)
def logout(response: Response) -> Response:
    """Returns the SAME injected `response`, not a fresh `Response(...)` -
    FastAPI only merges the injected response's headers (here, the
    delete_cookie Set-Cookie) onto the final response when the endpoint's
    return value ISN'T itself already a Response instance; returning a new
    one here would silently drop the cookie deletion, leaving the browser's
    session cookie (and thus the logged-in session) intact after "logout"."""
    response.delete_cookie(auth.SESSION_COOKIE_NAME, path="/")
    response.status_code = 204
    return response


@router.get("/me")
def me(user: auth.User = Depends(auth.get_current_web_user)) -> MeResponse:
    return _me(user)


class ChangePasswordRequest(BaseModel):
    currentPassword: str
    newPassword: str

    @field_validator("newPassword")
    @classmethod
    def _min_length(cls, v: str) -> str:
        return _validate_password_length(v)


@router.post("/change-password", status_code=204)
def change_password(
    body: ChangePasswordRequest,
    user: auth.User = Depends(auth.get_current_web_user),
) -> Response:
    """Session-only (no Bearer fallback) - same rationale as the api-keys
    endpoints: an API key must never be able to change the account password
    it's scoped under."""
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT password_hash FROM users WHERE id = %s", (user.id,))
        row = cur.fetchone()
        if row is None or not auth.verify_password(body.currentPassword, row[0]):
            raise HTTPException(status_code=401, detail="incorrect current password")
        new_hash = auth.hash_password(body.newPassword)
        cur.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s", (new_hash, user.id)
        )
    return Response(status_code=204)


class ApiKeyCreateRequest(BaseModel):
    label: str | None = None


class ApiKeyCreateResponse(BaseModel):
    id: str
    label: str | None
    keyPrefix: str
    key: str
    createdAt: str


class ApiKeyListItem(BaseModel):
    id: str
    label: str | None
    keyPrefix: str
    createdAt: str
    lastUsedAt: str | None
    revokedAt: str | None


@router.post("/api-keys", status_code=201)
def create_api_key(
    body: ApiKeyCreateRequest, user: auth.User = Depends(auth.get_current_web_user)
) -> ApiKeyCreateResponse:
    raw_key = auth.generate_key()
    prefix = auth.key_prefix(raw_key)
    hashed = auth.hash_key(raw_key)
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO api_keys (user_id, key_prefix, key_hash, label)
            VALUES (%s, %s, %s, %s) RETURNING id, created_at
            """,
            (user.id, prefix, hashed, body.label),
        )
        key_id, created_at = cur.fetchone()
    return ApiKeyCreateResponse(
        id=str(key_id), label=body.label, keyPrefix=prefix, key=raw_key,
        createdAt=created_at.isoformat(),
    )


@router.get("/api-keys")
def list_api_keys(
    user: auth.User = Depends(auth.get_current_web_user),
) -> list[ApiKeyListItem]:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, label, key_prefix, created_at, last_used_at, revoked_at
            FROM api_keys WHERE user_id = %s ORDER BY created_at DESC
            """,
            (user.id,),
        )
        rows = cur.fetchall()
    return [
        ApiKeyListItem(
            id=str(r[0]), label=r[1], keyPrefix=r[2],
            createdAt=r[3].isoformat(),
            lastUsedAt=r[4].isoformat() if r[4] else None,
            revokedAt=r[5].isoformat() if r[5] else None,
        )
        for r in rows
    ]


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_api_key(
    key_id: str, user: auth.User = Depends(auth.get_current_web_user)
) -> Response:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE api_keys SET revoked_at = now()
            WHERE id = %s AND user_id = %s AND revoked_at IS NULL
            """,
            (key_id, user.id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="unknown api key")
    return Response(status_code=204)
