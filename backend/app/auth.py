"""Web login (JWT cookie) + API-key auth (Phase A: remote_client_architecture.md §2).

Two separate identity mechanisms, both landing on the same `User`:

  * **Web session** - a JWT signed with `ARENACOACH_JWT_SECRET`, carried in an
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
attacker self-escalate to unlimited new keys.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import HTTPException, Request

from . import config
from .db import connection

SESSION_COOKIE_NAME = "ac_session"
_JWT_ALG = "HS256"
SESSION_TTL = timedelta(days=7)

_UNAUTHORIZED = HTTPException(status_code=401, detail="not authenticated")


@dataclass
class User:
    id: str
    email: str
    display_name: str | None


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


def _lookup_user_by_id(user_id: str) -> User | None:
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, email, display_name FROM users WHERE id = %s", (user_id,)
        )
        row = cur.fetchone()
    if row is None:
        return None
    return User(id=str(row[0]), email=row[1], display_name=row[2])


def _lookup_user_by_api_key(raw_key: str) -> User | None:
    hashed = hash_key(raw_key)
    with connection.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT u.id, u.email, u.display_name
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
    return User(id=str(row[0]), email=row[1], display_name=row[2])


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
