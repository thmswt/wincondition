"""FastAPI application entrypoint.

    uvicorn backend.app.main:app --reload   # from the repo root

Phase 1: file-backed, single worker, no database. CORS is open to the Vite dev
server. The router contract here is what Phase 2 must preserve when it swaps the
repository layer for Postgres/Timescale/pgvector.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import __version__, config, spell_import
from .routers import brain, classes, comps, matches, spells, watcher

app = FastAPI(
    title="ArenaCoach API",
    version=__version__,
    summary="Phase 1 backend serving ARF replay documents to the web app.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(matches.router)
app.include_router(spells.router)
app.include_router(classes.router)
app.include_router(brain.router)
app.include_router(comps.router)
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
    }
