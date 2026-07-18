"""FastAPI application entrypoint.

    uvicorn backend.app.main:app --reload   # from the repo root

Phase 1: file-backed, single worker, no database. CORS is open to the Vite dev
server. The router contract here is what Phase 2 must preserve when it swaps the
repository layer for Postgres/Timescale/pgvector.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import __version__, config, spell_import, spells_repo, store
from .routers import (admin, auth, brain, characters, classes, client, comps,
                      dashboard, matches, settings, spells, watcher)

log = logging.getLogger(__name__)

app = FastAPI(
    title="WinCondition API",
    version=__version__,
    summary="Phase 1 backend serving ARF replay documents to the web app.",
)

try:
    # Make analyzer/spells.py read from Postgres instead of spells.json when
    # that's the configured storage backend (no-op in file mode). Isolated so
    # a transient DB outage at boot degrades to the JSON snapshot rather than
    # crashing the app; spell_import.py re-syncs after every DB write anyway.
    spells_repo.sync_analyzer_cache()
except Exception:
    log.exception("spells_repo.sync_analyzer_cache() failed at startup - "
                   "falling back to reference/spells.json for this process")

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(matches.router)
app.include_router(dashboard.router)
app.include_router(spells.router)
app.include_router(classes.router)
app.include_router(brain.router)
app.include_router(comps.router)
app.include_router(settings.router)
app.include_router(client.router)
app.include_router(characters.router)

# The watcher tails a server-local filesystem path - only safe/meaningful for
# same-machine local dev (file backend). Hosted/multi-tenant deployment
# (WINCONDITION_STORAGE=postgres) doesn't mount it; the desktop client (Phase C)
# replaces its job instead.
if store.backend != "postgres":
    app.include_router(watcher.router)


@app.get("/health", tags=["meta"])
def health() -> dict:
    """Liveness + where the backend is reading data from."""
    return {
        "status": "ok",
        "version": __version__,
        "outDir": str(config.OUT_DIR),
        "spellsDb": config.SPELLS_JSON.is_file(),
        "classesDb": config.CLASSES_JSON.is_file(),
        "spellImport": spell_import.status(),
        # Mirrors the gating above - lets the frontend hide/disable the
        # watcher control instead of polling a route that isn't mounted.
        "watcherEnabled": store.backend != "postgres",
    }
