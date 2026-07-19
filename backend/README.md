# WinCondition backend (Phase 1)

A thin **FastAPI** layer over the `analyzer/` pipeline. It reads the versioned
**ARF** documents the analyzer writes to `out/` (and the spell DB) and serves
them to the web app. No database — the ARF JSON *is* the contract. See
`../ARCHITECTURE.md` for the two-phase plan; Phase 2 swaps the repository layer
for Postgres/Timescale/pgvector without changing this API surface.

## Run it

```bash
# from the repo root
python -m venv .venv && . .venv/Scripts/activate    # Windows; use bin/activate on *nix
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload
```

Then open <http://127.0.0.1:8000/docs> for the OpenAPI explorer.

Generate a match to serve first (writes `out/replay.arf.json`):

```bash
python analyze.py logs/WoWCombatLog.txt
```

On Windows consoles set `PYTHONIOENCODING=utf-8` so player names print.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET  | `/health` | liveness + data locations |
| GET  | `/matches` | match summaries (metadata only) — Dashboard / History |
| POST | `/matches` | upload a raw combat log → `202` + job id (analyzed in background; **multi-match logs are split into one match each**) |
| GET  | `/matches/jobs/{jobId}` | poll ingestion status → `{status, matchIds, matchCount, error}` |
| GET  | `/matches/{id}` | full ARF document |
| GET  | `/matches/{id}/replay` | snapshots + events + cooldown/purge timelines |
| GET  | `/matches/{id}/mistakes` | detected mistakes |
| GET  | `/matches/{id}/statistics` | Stage-5 tallies |
| GET  | `/matches/{id}/coaching` | coaching context + prompt + cached report (if generated) |
| POST | `/matches/{id}/coaching` | generate the Claude coaching report (cached; `?force=true` to redo) |
| GET  | `/spells/by-id/{id}` · `/spells/by-name/{name}` | spell tooltips |
| GET  | `/brain/search?q=` | RAG search — stub until Phase 2 |

## Layout

```
backend/app/
  config.py        paths + CORS; puts repo root on sys.path so `import analyzer` works
  analysis.py      the only seam to the analyzer pipeline (raw log -> ARF + prompt)
  segmenter.py     split a combat log into per-match segments (shared: upload + watcher)
  ingest.py        segment -> ARF -> persisted match (shared ingest helper)
  watcher.py       live log watcher (tails the game folder, auto-ingests matches)
  coach.py         LLM coaching report via the local Claude Code CLI
  store.py         repository dispatcher: picks file vs postgres by WINCONDITION_STORAGE
  store_file.py    file-backed backend (mtime-cached ARF reads from out/)
  store_pg.py      Postgres backend: reconstructs the ARF from the DB (Phase 2)
  db/              connection + ARF->DB loader (load_arf.py) + seed_guides.py
  jobs.py          in-process background ingestion tracking (multi-match uploads)
  brain.py         matchup-guide knowledge base (CRUD)
  spells_repo.py   spell lookups via analyzer/spells.py
  routers/         matches, spells, brain, watcher
  main.py          FastAPI app + CORS + router wiring
```

## Storage backend (file vs Postgres)

The API reads through `store.py`, which selects a backend from `WINCONDITION_STORAGE`:

- `file` (default) — serves `out/*.arf.json` directly. No DB needed.
- `postgres` — serves from the Phase 2 Postgres + TimescaleDB instance (see
  `../db/README.md`). Bring the DB up (`docker compose up -d`), load a match
  (`python -m backend.app.db.load_arf out/replay.arf.json`), then run the API
  with `WINCONDITION_STORAGE=postgres`.

Both backends serve the **same ARF payload** — `store_pg.load_arf` reconstructs a
document that deep-equals the file one — so endpoints and the frontend are
unchanged either way. Uploads (`POST /matches`) persist to whichever backend is
active.

## Config (env vars)

| Var | Default |
|---|---|
| `WINCONDITION_OUT_DIR` | `<repo>/out` |
| `WINCONDITION_UPLOAD_DIR` | `<repo>/backend/uploads` |
| `WINCONDITION_SPELLS_JSON` | `<repo>/reference/spells.json` |
| `WINCONDITION_CLASSES_JSON` | `<repo>/reference/classes.json` |
| `WINCONDITION_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` |
| `WINCONDITION_STORAGE` | `file` (or `postgres`) |
| `WINCONDITION_DATABASE_URL` | `postgresql://wincondition:wincondition@localhost:5432/wincondition` |

## Phase 1 limits (intentional)

- **Single worker.** Job state is in-memory (`jobs.py`); it's lost on restart and
  not shared across workers. Phase 2 uses a real task queue.
- **No auth.** Storage can be files (default) or Postgres (`WINCONDITION_STORAGE`).
- **LLM coaching** runs through the local **Claude Code CLI** (`claude -p`), which
  authenticates with the user's Claude Pro/Max subscription — no API key. The
  call is headless (prompt on stdin, all tools disabled) and the report is cached
  (Postgres `match_summaries`, or `out/<id>.coaching.json` for the file backend).
  See `app/coach.py`. The Stage-6 match context is supplemented with the Brain's
  curated matchup guide for this comp matchup when one exists (`matchupKnowledge`,
  exact-match lookup); **embedding-based semantic RAG is still deferred.**

## LLM config (env vars)

| Var | Default | Purpose |
|---|---|---|
| `WINCONDITION_LLM_PROVIDER` | `claude_cli` | coaching backend: `claude_cli`, `anthropic_api`, or `openrouter` |
| `WINCONDITION_CLAUDE_BIN` | `claude` on PATH | path to the Claude Code CLI (`claude_cli` only) |
| `ANTHROPIC_API_KEY` | unset | Anthropic Messages API key (`anthropic_api` only) |
| `OPENROUTER_API_KEY` | unset | OpenRouter API key (`openrouter` only) |
| `WINCONDITION_OPENROUTER_MODEL` | `coach.DEFAULT_OPENROUTER_MODEL` | override the `:free` model OpenRouter uses |

The model is `coach.default_model()` — `claude-sonnet-5` for `claude_cli`/
`anthropic_api`, or the OpenRouter model above for `openrouter`.
