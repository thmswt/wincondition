"""WinCondition Phase 1 backend — a thin FastAPI layer over the analyzer pipeline.

Reads the versioned ARF documents the analyzer produces (and the spell DB) off
disk and serves them to the web app. No database: the ARF JSON *is* the
contract (see ARCHITECTURE.md). Phase 2 swaps the repository layer for
Postgres/Timescale/pgvector without changing this API surface.
"""

__version__ = "0.1.0"
