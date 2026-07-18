"""Runtime configuration and path wiring for the Phase 1 backend.

The backend lives in a subdirectory but must `import analyzer`, so the repo root
is placed on sys.path here (importing this module is enough). All filesystem
locations are resolved relative to the repo root and overridable via env vars so
the same code runs in dev and in a container.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# backend/app/config.py -> repo root is two parents up from this file's dir.
REPO_ROOT = Path(__file__).resolve().parents[2]

# Make `from analyzer import ...` work regardless of the launch directory.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _path_env(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    return Path(raw).resolve() if raw else default


# Where analyzed ARF documents + prompts live. Mirrors analyze.py's default.
OUT_DIR = _path_env("WINCONDITION_OUT_DIR", REPO_ROOT / "out")

# Uploaded raw combat logs awaiting / after analysis.
UPLOAD_DIR = _path_env("WINCONDITION_UPLOAD_DIR", REPO_ROOT / "backend" / "uploads")

# Spell DB — read-only reference for tooltips. spells.py is the canonical reader;
# this path is only used for a fast existence check / direct load fallback.
SPELLS_JSON = _path_env("WINCONDITION_SPELLS_JSON", REPO_ROOT / "reference" / "spells.json")

# Class/spec DB — read-only reference for presentation + inference.
# analyzer/classes.py is the canonical reader; this path is only used for a
# fast existence check.
CLASSES_JSON = _path_env("WINCONDITION_CLASSES_JSON", REPO_ROOT / "reference" / "classes.json")

# Auto-fetch any spell referenced by a newly-ingested match that isn't in the
# spell DB yet (backend/app/spell_import.py), in a background thread. On by
# default; set to "0"/"false"/"no" to disable (e.g. offline dev, or to avoid
# hitting Wowhead during a big backfill).
SPELL_AUTOIMPORT_ENABLED = os.environ.get(
    "WINCONDITION_SPELL_AUTOIMPORT", "1"
).strip().lower() not in ("0", "false", "no")

# Live WoW combat-log directory the watcher tails. Defaults to the anniversary
# client's path; override for a different install. The watcher follows the newest
# `WoWCombatLog*.txt` in here.
WOW_LOG_DIR = _path_env(
    "WINCONDITION_WOW_LOG_DIR",
    Path(r"C:\Program Files (x86)\World of Warcraft\_anniversary_\Logs"),
)

# How often (seconds) the watcher polls the log file for new lines.
WATCHER_POLL_SECONDS = float(os.environ.get("WINCONDITION_WATCHER_POLL_SECONDS", "1.0"))

# Backstop: finalize an in-progress arena segment after this many seconds with no
# new combat-log lines, in case a match ends without a detectable team wipe or
# zone-change-out (so the watcher can never get stuck "Recording").
WATCHER_IDLE_FINALIZE_SECONDS = float(
    os.environ.get("WINCONDITION_WATCHER_IDLE_FINALIZE_SECONDS", "120"))

# Optional: the ArenaAnalytics addon's SavedVariables .lua file (faction/
# race/rated-or-skirmish/MMR/rating enrichment - none of this is in the
# combat log itself, see analyzer/arena_analytics.py). Local single-machine
# dev only (backend and WoW client share a filesystem) - the hosted/
# multi-tenant path is per-user, uploaded by the desktop client alongside
# each match (see arena_analytics_upload_path() below and
# routers/matches.py: upload_match's `arena_analytics` field). Unset means
# the feature is simply off for the in-process watcher.
_ARENA_ANALYTICS_RAW = os.environ.get("WINCONDITION_ARENA_ANALYTICS_PATH")
ARENA_ANALYTICS_PATH = Path(_ARENA_ANALYTICS_RAW).resolve() if _ARENA_ANALYTICS_RAW else None


def arena_analytics_upload_path(user_id: str) -> Path:
    """Where a user's desktop-client-uploaded ArenaAnalytics SavedVariables
    snapshot is cached — one file per user, always overwritten by the latest
    upload (see ingest.py's `_enrich_from_arena_analytics`, which mtime-keys
    its parse cache so a newer upload invalidates it automatically)."""
    return UPLOAD_DIR / f"arena-analytics-{user_id}.lua"

# CORS origins for the Vite dev server (comma-separated env override).
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "WINCONDITION_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if o.strip()
]

# Signs the web-session JWT cookie (backend/app/auth.py). Required whenever
# the API is Postgres-backed (auth.py's queries are Postgres-only by
# construction) - fail loudly at import time rather than 500ing on first
# login, so a misconfigured deployment is caught before it's live.
JWT_SECRET = os.environ.get("WINCONDITION_JWT_SECRET")
_STORAGE = os.environ.get("WINCONDITION_STORAGE", "file").strip().lower()
if _STORAGE in ("pg", "postgres", "postgresql") and not JWT_SECRET:
    raise RuntimeError(
        "WINCONDITION_JWT_SECRET must be set when WINCONDITION_STORAGE=postgres "
        "(backend/app/auth.py signs web-session JWTs with it)"
    )

# Emails auto-promoted to role='admin' (backend/app/auth.py) - the bootstrap
# path for the very first admin, since invites can only be created by an
# existing admin. Empty is a safe default (no auto-admins), so no fail-fast
# check like JWT_SECRET's above.
ADMIN_EMAILS = frozenset(
    e.strip().lower()
    for e in os.environ.get("WINCONDITION_ADMIN_EMAILS", "").split(",")
    if e.strip()
)

# Ensure writable dirs exist so the first upload / analysis doesn't 500.
OUT_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
