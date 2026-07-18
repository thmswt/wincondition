# WinCondition Watcher (desktop client)

Phase C of `docs/history/remote_client_architecture.md`: a standalone
Electron + TypeScript tray app that tails a player's WoW combat log and
uploads completed arena matches to the hosted WinCondition backend, so analysis
doesn't require running anything on the same machine as the backend.

Own package, own branding — **never imports `backend/app/*`** (no FastAPI/
psycopg pulled into the bundle). `src/main/watcher/segmenter.ts` is a direct
TypeScript port of `backend/app/segmenter.py`'s `MatchSegmenter`, parity-
checked against it (see below), not a shared import — the client isn't
Python.

## Layout

```
src/
  shared/types.ts          types shared by main/preload/renderer
  main/
    index.ts                app entrypoint: tray, window, wiring
    config.ts                userData/config.json + WoW log-dir autodetect
    tray.ts                  Tray + status menu
    windows.ts                main BrowserWindow
    ipc.ts                    ipcMain handlers
    watcher/
      parser.ts               port of analyzer/parser.py's line-splitting primitives
      segmenter.ts             port of backend/app/segmenter.py's MatchSegmenter
      runtime.ts               tail loop + upload orchestration (mirrors watcher.py)
      uploader.ts              POST /matches + poll /matches/jobs/{id}, retry+backoff
      queue.ts                 filesystem offline spool
  preload/index.ts            contextBridge -> window.wincondition
  renderer/                   React UI (Watcher + Settings tabs)
scripts/
  dump_segments.py            dumps segmenter.py's output as JSON
  parity-check.ts             diffs it against segmenter.ts's output
```

## Develop

```
npm install
npm run dev          # electron-vite dev server + Electron, with HMR
npm run typecheck    # tsc --noEmit, main + renderer
npm run parity-check # requires Python on PATH; checks against logs/WoWCombatLog.txt
```

Config lives in `%APPDATA%\WinCondition Watcher\config.json` on Windows
(Electron's `app.getPath('userData')`). Set the backend URL and an API key
(generated from the web app's Settings → API Keys page) before starting the
watcher — without a key, uploads are skipped and segments just accumulate in
the offline queue.

The API key is encrypted at rest via Electron's `safeStorage` (OS-backed:
DPAPI on Windows, Keychain on macOS, libsecret on Linux) — `config.json`
stores `apiKeyEncrypted` (base64), not the raw key, whenever that backend is
available. Falls back to a plaintext `apiKey` field only where it isn't
(e.g. a headless/keyring-less Linux setup); an existing plaintext config
from before this was added is transparently migrated to encrypted form on
next launch.

## Package

```
npm run package:win   # unsigned NSIS installer under dist/
```

Unsigned builds trip Windows Defender/SmartScreen on another machine — see
the architecture doc's "Antivirus false positives" section before shipping a
real release. Set `CSC_LINK`/`CSC_KEY_PASSWORD` for a signed build once a
code-signing certificate is available. `build/icon.png` and the
`build/tray-*.png` icons are flat placeholders — swap them for real branding
before release.

## What's deliberately out of scope for v1

Mirrors the architecture doc's phasing: no silent auto-update (passive
`GET /client/latest-version` check + tray notification only), no multi-WoW-
install support (one log dir per client instance), no "Claimed Characters"
UI (there's no Battle.net verification anywhere in this backend — the
`design_desktop_app/` mockup's Characters tab isn't backed by anything real
and was intentionally dropped rather than built as fake UI).
