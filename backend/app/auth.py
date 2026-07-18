"""Web login (JWT cookie) + API-key auth (Phase A: remote_client_architecture.md §2).

Two separate identity mechanisms, both landing on the same `User`:

  * **Web session** - a JWT signed with `WINCONDITION_JWT_SECRET`, carried in an
    httpOnly `ac_session` cookie, issued by `routers/auth.py`'s signup/login.
    Validated by `get_current_web_user`.
  * **API key** - `ac_live_<random>`, issued from the Settings page for the
    (future, Phase C) desktop log-watcher client, sent as
    `Authorization: Bearer <key>`. Only the SHA-256 hash is stored (a
    high-entropy random key needs no slow KDF - unlike a user-chosen
    password, there's no brute-force concern argon2/bcrypt's slowness would
    defend against).

`get_current_user` accepts *either* (Bearer key if present - and does NOT
fall back to the cookie if that key is invalid, so a bad key fails closed
rather than silently succeeding via a stray cookie - else the session
cookie). This is what `routers/matches.py`/`dashboard.py`/`comps.py` use, so
today's browser-only traffic (cookie) and the future desktop client (API
key) both work through the same dependency with no later changes needed
there.

`get_current_web_user` accepts the session cookie ONLY, no Bearer fallback.
`routers/auth.py` uses this for its own account/key-management endpoints
(`/auth/me`, `/auth/api-keys*`) - an API key must never be able to mint or
revoke other API keys, since a single leaked key would otherwise let an
attacker self-escalate to unlimited new keys. `require_admin` builds on it
the same way for `routers/admin.py`.

Every `User` also carries `role` ("admin"|"member", groundwork for a future
finer-grained permission system - nothing beyond the admin area checks it
yet) and `is_active` (a deactivated account's session dies on its very next
request, since the lookup functions below refuse to hydrate a `User` for an
inactive row).
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request

from . import config
from .db import connection

SESSION_COOKIE_NAME = "ac_session"
_JWT_ALG = "HS256"
SESSION_TTL = timedelta(days=7)

_UNAUTHORIZED = HTTPException(status_code=401, detail="not authenticated")

Role = Literal["admin", "member"]


@dataclass
class User:
    id: str
    email: str
    display_name: str | None
    role: Role
    is_active: bool


# --- passwords --------------------------------------------------------------


def hash_password(raw: str) -> str:
    return bcrypt.hashpw(raw.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(raw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(raw.encode("utf-8"), hashed.encode("ascii"))
    except ValueError:
        return False


# --- API keys -----------------------------------------------------------


def generate_key() -> str:
    """`ac_live_<32+ url-safe chars>`. Returned raw exactly once, at creation."""
    return f"ac_live_{secrets.token_urlsafe(24)}"


def generate_invite_token() -> str:
    """`ac_invite_<32+ url-safe chars>` - distinct prefix from generate_key()'s
    `ac_live_` so a token is recognizable by purpose at a glance. Hashed and
    prefixed via the same key_prefix()/hash_key() below (generic string ops
    despite the "key" naming - reused as-is rather than duplicated)."""
    return f"ac_invite_{secrets.token_urlsafe(24)}"


def key_prefix(raw_key: str) -> str:
    """First ~12 chars, safe to display/list (never enough to brute-force)."""
    return raw_key[:12]


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


# --- session JWT --------------------------------------------------------


def create_session_token(user_id: str, email: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "email": email,
        "iat": now,
        "exp": now + SESSION_TTL,
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=_JWT_ALG)


def _decode_session_token(token: str) -> str | None:
    """The `sub` (user id) claim, or None if the token is missing/expired/invalid."""
    try:
        payload = jwt.decode(token, config.JWT_SECRET, algorithms=[_JWT_ALG])
    except jwt.PyJWTError:
        return None
    return payload.get("sub")


# --- lookups -------------------------------------------------------------


def _sync_admin_role(user_id: str, email: str, role: str) -> str:
    """Promotes to 'admin' if `email` is in config.ADMIN_EMAILS and isn't
    already - one-way (removing an email later doesn't auto-demote, that's a
    manual admin-area action). Cheap: a set-membership check on every
    request, with a write only the first time after being added to the env
    var, so a promotion takes effect on the very next request with no
    re-login required."""
    if role == "admin" or email.lower() not in config.ADMIN_EMAILS:
        return role
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute("UPDATE users SET role = 'admin' WHERE id = %s", (user_id,))
    return "admin"


def _lookup_user_by_id(user_id: str) -> User | None:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, email, display_name, role, is_active FROM users WHERE id = %s",
            (user_id,),
        )
        row = cur.fetchone()
    if row is None:
        return None
    # A deactivated account's live JWT session dies on its very next request
    # - there's no session-id in the token to revoke by otherwise.
    if not row[4]:
        return None
    role = _sync_admin_role(str(row[0]), row[1], row[3])
    return User(id=str(row[0]), email=row[1], display_name=row[2], role=role, is_active=row[4])


def _lookup_user_by_api_key(raw_key: str) -> User | None:
    hashed = hash_key(raw_key)
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT u.id, u.email, u.display_name, u.role, u.is_active
            FROM api_keys k JOIN users u ON u.id = k.user_id
            WHERE k.key_hash = %s AND k.revoked_at IS NULL
            """,
            (hashed,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        cur.execute(
            "UPDATE api_keys SET last_used_at = now() WHERE key_hash = %s",
            (hashed,),
        )
    if not row[4]:
        return None
    role = _sync_admin_role(str(row[0]), row[1], row[3])
    return User(id=str(row[0]), email=row[1], display_name=row[2], role=role, is_active=row[4])


# --- FastAPI dependencies -------------------------------------------------


def _user_from_cookie(request: Request) -> User | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    user_id = _decode_session_token(token)
    if user_id is None:
        return None
    return _lookup_user_by_id(user_id)


def get_current_web_user(request: Request) -> User:
    """Cookie/JWT only - no Bearer fallback. For account/key management."""
    user = _user_from_cookie(request)
    if user is None:
        raise _UNAUTHORIZED
    return user


def require_admin(user: User = Depends(get_current_web_user)) -> User:
    """Cookie-only (via get_current_web_user), never API-key - admin actions
    (inviting users, changing roles, deactivating accounts) are at least as
    sensitive as changing your own password, which already gets this same
    treatment, and there's no legitimate reason the desktop client's API key
    should ever reach an admin endpoint."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="admin only")
    return user


def get_current_user(request: Request) -> User:
    """Bearer API key if present (fails closed - no cookie fallback for a bad
    key), else the session cookie. For match data endpoints."""
    authorization = request.headers.get("authorization")
    if authorization and authorization.lower().startswith("bearer "):
        raw_key = authorization[len("Bearer "):].strip()
        user = _lookup_user_by_api_key(raw_key)
        if user is None:
            raise _UNAUTHORIZED
        return user
    user = _user_from_cookie(request)
    if user is None:
        raise _UNAUTHORIZED
    return user
