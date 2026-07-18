# WinCondition

An AI coaching system for World of Warcraft (TBC Classic) arena — turns a raw
combat log into structured, versioned replay data, runs deterministic
mistake/positive-play detection over it, and generates an LLM coaching
report grounded in a curated knowledge base of matchup/class guides and
arena principles.

The project ships under two brands depending on where you're standing:
**WinCondition** is the repo/backend/in-game-addon name; **WinCondition** is the
consumer-facing brand for the web app and desktop client.

## What's in here

Three largely independent pieces, tied together by one artifact — the
**ARF (Arena Replay Format) document** — and one knowledge base:

1. **`WinCondition/`** — the in-game WoW addon (Lua): matchup detection, a
   pre-pull briefing UI, and a local strategy DB. Runs standalone inside the
   WoW client; not touched by the analyzer at runtime.
2. **`analyzer/` + `analyze.py`** — the offline pipeline that turns a raw
   combat log into an ARF document: parsing → replay reconstruction → a
   per-tick state engine → event/mistake/positive-play detection →
   statistics → an LLM coaching prompt. Deterministic and LLM-free; the
   language model only ever sees the finished Stage-6 prompt.
3. **`backend/` + `frontend/` + `client/`** — the hosted service: a FastAPI
   backend that ingests ARF documents into Postgres, serves them to a React
   web app, and renders LLM coaching reports; an Electron desktop client
   that tails a player's live combat log and uploads finished matches so
   nothing needs to run on the same machine as the backend.

## Data flow

```mermaid
flowchart TD
    subgraph Game["In-game (WoW client)"]
        WoW["WoW Combat Log<br/>WoWCombatLog.txt"]
        Addon["WinCondition addon<br/>matchup detection + briefing UI"]
    end

    subgraph Local["Player's machine"]
        Watcher["Desktop Watcher<br/>client/ (Electron)"]
        CLI["analyze.py CLI<br/>offline, no server needed"]
    end

    subgraph Pipeline["analyzer/ pipeline (deterministic, no LLM)"]
        direction LR
        P1["Stage 1<br/>parser + replay"] --> P2["Stage 2<br/>state engine"]
        P2 --> P3["Stage 3<br/>event detection"]
        P3 --> P4["Stage 4<br/>mistake rules"]
        P4 --> P5["Stage 5<br/>statistics + context"]
        P5 --> P6["Stage 6<br/>coaching prompt"]
    end

    ARF[("ARF document<br/>versioned JSON")]
    LocalFile["out/*.arf.json (local file)"]

    subgraph Backend["backend/ (FastAPI)"]
        Ingest["Ingest + auth<br/>per-user match isolation"]
        DB[("Postgres<br/>+ TimescaleDB + pgvector")]
        Brain["Brain / RAG<br/>matchup + class guides, principles"]
        Chat["LLM Coach<br/>report + chat"]
    end

    Frontend["Web app<br/>frontend/ (React)"]

    LuaKB["WinCondition/Matchups/Data<br/>curated matchup Lua"]
    MdKB["db/files/*.md<br/>guides, principles, tier lists"]

    WoW -->|"tails live"| Watcher
    WoW -->|"read once, offline"| CLI
    Watcher -->|"uploads raw log segment"| Ingest
    Ingest -->|"invokes server-side, same code"| Pipeline
    CLI -->|"invokes directly"| Pipeline
    Pipeline --> ARF
    ARF -->|"server-side run"| DB
    ARF -.->|"CLI run, local only"| LocalFile
    DB --> Brain
    Brain --> Chat
    Chat -->|"coaching report + chat"| Frontend
    DB -->|"match history, replay, stats"| Frontend

    WoW -.->|"live game API, separate from the log"| Addon
    LuaKB -->|"db/generate_matchup_markdown.py"| MdKB
    MdKB -->|"seeds kb_documents"| DB
```

The addon and the hosted service share one knowledge source (the matchup
guides start as curated Lua in `WinCondition/Matchups/Data/`, are converted to
Markdown, and seed the same `kb_documents` table the LLM coach retrieves
from) but otherwise run independently — the addon never calls the backend,
and the backend never touches WoW's live game API.

## Components

| Path | What | More detail |
|---|---|---|
| `WinCondition/` | In-game addon (Lua) | — |
| `analyzer/`, `analyze.py` | Deterministic combat-log → ARF pipeline | `CLAUDE.md` |
| `backend/` | FastAPI service: ingest, auth, Brain/RAG, chat | `db/README.md` (storage layer) |
| `frontend/` | React web app (Dashboard, Matches, Replay, Chat, Brain, Comps) | — |
| `client/` | Electron desktop watcher (live log tail + character claim) | `client/README.md` |
| `db/` | Postgres + TimescaleDB + pgvector schema, migrations, seed data | `db/README.md` |
| `reference/` | Curated spell/class/spec databases (`spells.json`, `classes.json`) | `CLAUDE.md` |
| `tools/` | Standalone maintenance/dev scripts (spell DB rebuild, matchup coverage, character-claim testing, …) | — |
| `design/`, `design_desktop_app/`, `design_frontend/` | Static UI mockups, not shipped code | — |

## Documentation

- **`CLAUDE.md`** — the detailed guide to the analyzer pipeline: combat-log
  format quirks, the spell/class databases, storage architecture, and the
  design principles the detection rules follow.
- **`docs/events.md`**, **`docs/mistakes.md`**, **`docs/pro_plays.md`**,
  **`docs/statistics.md`** — per-stage coverage docs: exactly what Stages
  3–5 detect/tally today, what's verified against the bundled sample log,
  and known gaps.
- **`PROMPT_TEMPLATE.md`** / **`CHAT_PROMPT_TEMPLATE.md`** — the source-of-truth
  templates for the Stage-6 coaching report prompt and the Coach Chat prompt.
- **`db/README.md`** — the storage layer: why one Postgres container, the
  file/Postgres backend switch, migrations.
- **`client/README.md`** — the desktop watcher's architecture and IPC layout.

(`docs/history/` holds superseded planning docs from earlier project phases —
useful as archaeology, not as current reference.)

## Getting started

Pure-Python, dependency-free path (no server, no Docker):

```
python analyze.py logs/WoWCombatLog.txt --summary
```

This runs the full deterministic pipeline over the bundled sample log and
prints a human-readable digest, writing `out/replay.arf.json` and
`out/replay.prompt.txt`.

For the hosted service (backend + Postgres + frontend, optionally the
desktop watcher), see `db/README.md` for bringing up the database
(`docker-compose up -d`) and `client/README.md` for the desktop client.
`.env.example` lists every environment variable the backend reads
(`WINCONDITION_STORAGE`, `WINCONDITION_DATABASE_URL`, `WINCONDITION_JWT_SECRET`, …).
