# WinCondition frontend (Phase 1)

React port of the `frontend_mockup/` design ("WinCondition"), wired to the FastAPI
backend. Vite + React + TypeScript + Tailwind + TanStack Query + React Router —
the stack from `../ARCHITECTURE.md`.

## Run it

Start the backend first (from the repo root):

```bash
uvicorn backend.app.main:app --reload          # serves on :8000
```

Then the frontend:

```bash
cd frontend
npm install
npm run dev                                     # http://localhost:5173
```

The Vite dev server proxies `/api/*` → `http://127.0.0.1:8000` (see
`vite.config.ts`), so there's no CORS in dev. Point it elsewhere with
`VITE_API_TARGET`. In production set `VITE_API_BASE` to the deployed API origin.

Generate a match for it to show first:

```bash
python analyze.py logs/WoWCombatLog.txt        # writes out/replay.arf.json
```

## Layout

```
src/
  api/         client.ts (fetch), types.ts (ARF types), hooks.ts (TanStack Query)
  lib/wow.ts   class colors, comp letters, clock/severity formatters
  components/   Sidebar, shared UI primitives
  pages/
    Dashboard, Matches, MatchDetail, Brain, Comps, Drills, Settings
    tabs/      Overview, Replay, Mistakes, Coaching   (match-detail tabs)
  App.tsx      routes; main.tsx providers (Query + Router)
```

## What's wired vs. scaffolded

- **Live against the backend:** Dashboard (aggregates `/matches`), Matches list
  + log upload, Match → Overview / Replay / Mistakes / Coaching, Settings
  (`/health`), Brain search (`/brain/search` stub).
- **Replay** has a working scrubber over `stateSnapshots` (play/pause, speed,
  step, key-event ticks) rendering per-player HP/mana/auras + an event feed.
- **Coaching** surfaces the deferred-LLM state honestly: the real Stage-6 prompt
  is viewable; no fabricated report. The Claude call + RAG land in Phase 2.
- **Comps / Drills** are themed placeholders — they need match history /
  knowledge-base content that arrives with more data.

## Theme

All colors + fonts live in `tailwind.config.js` (the `arena` palette), lifted
from the mockup. Use those tokens rather than hardcoding hexes.
