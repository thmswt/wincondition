/**
 * JSON config under Electron's userData dir
 * (`%APPDATA%\WinCondition Watcher\config.json` on Windows) — see
 * docs/history/remote_client_architecture.md §4 "client/src/config.ts".
 *
 * `apiKey` is encrypted at rest via Electron's `safeStorage` (OS-backed:
 * DPAPI on Windows, Keychain on macOS, libsecret on Linux) whenever that
 * backend is available, so a plain filesystem read of config.json doesn't
 * hand over a working credential. `loadConfig`/`saveConfig` must only run
 * after `app.whenReady()` — safeStorage throws if called earlier (see
 * main/index.ts, which now loads config inside the ready handler instead of
 * at module top-level).
 */

import { app, safeStorage } from "electron";
import fs from "node:fs";
import path from "node:path";
import type { AppConfig, DetectedLogDir } from "@shared/types";

const CONFIG_FILE = "config.json";

// The FastAPI app mounts its routers at its own root (/matches, /health,
// ...) — there is no /api prefix baked into the backend itself. "/api" only
// exists in front of it: the web frontend's Vite dev proxy strips it, and a
// hosted deployment's Caddy reverse-proxy strips it too (see
// docs/history/remote_client_architecture.md §5's Caddyfile). So this
// default (talking directly to a local `uvicorn` process, no proxy in
// front) must NOT include /api — but a hosted backendUrl should be set to
// `https://<domain>/api` to go through Caddy.
// Exported so main/index.ts has a safe placeholder to initialize
// `currentConfig` with before app.whenReady() fires — loadConfig() itself
// can't run that early (safeStorage would throw).
export const DEFAULT_CONFIG: AppConfig = {
  apiKey: "",
  backendUrl: "http://localhost:8000",
  frontendUrl: "http://localhost:5173",
  wowLogDir: "",
  pollSeconds: 1.0,
  autoStart: false,
  minimizeToTray: true,
  notifyOnUpload: true,
  arenaAnalyticsPath: "",
  theme: "system",
};

// On-disk shape differs from AppConfig: apiKey is split out and encrypted
// (base64 of safeStorage.encryptString's Buffer) whenever the OS backend is
// available. `apiKey` (plaintext) only appears as a fallback when it isn't
// — e.g. some headless/keyring-less Linux setups — and as the legacy shape
// from before this field existed, which loadConfig transparently migrates.
interface StoredConfig extends Omit<AppConfig, "apiKey"> {
  apiKey?: string;
  apiKeyEncrypted?: string;
}

function encryptApiKey(apiKey: string): Pick<StoredConfig, "apiKey" | "apiKeyEncrypted"> {
  if (!apiKey) return { apiKey: "" };
  if (!safeStorage.isEncryptionAvailable()) {
    console.warn(
      "[config] OS-backed encryption unavailable — storing the API key in plaintext"
    );
    return { apiKey };
  }
  return { apiKeyEncrypted: safeStorage.encryptString(apiKey).toString("base64") };
}

function decryptApiKey(stored: Partial<StoredConfig>): string {
  if (stored.apiKeyEncrypted) {
    if (!safeStorage.isEncryptionAvailable()) {
      // Can't decrypt without the OS backend (moved to a different
      // machine/user, or the keyring is gone) — never crash startup over
      // this, just drop the key and let the user re-paste it in Settings.
      return "";
    }
    try {
      return safeStorage.decryptString(Buffer.from(stored.apiKeyEncrypted, "base64"));
    } catch {
      return "";
    }
  }
  return stored.apiKey ?? "";
}

function configPath(): string {
  return path.join(app.getPath("userData"), CONFIG_FILE);
}

export function loadConfig(): AppConfig {
  try {
    const raw = fs.readFileSync(configPath(), "utf-8");
    const parsed = JSON.parse(raw) as Partial<StoredConfig>;
    const { apiKey: _legacyApiKey, apiKeyEncrypted: _encrypted, ...rest } = parsed;
    return { ...DEFAULT_CONFIG, ...rest, apiKey: decryptApiKey(parsed) };
  } catch {
    return { ...DEFAULT_CONFIG };
  }
}

export function saveConfig(cfg: AppConfig): void {
  const { apiKey, ...rest } = cfg;
  const stored: StoredConfig = { ...rest, ...encryptApiKey(apiKey) };
  fs.mkdirSync(path.dirname(configPath()), { recursive: true });
  fs.writeFileSync(configPath(), JSON.stringify(stored, null, 2), "utf-8");
}

// WoW installs the anniversary/classic/retail clients side by side under one
// root, each with its own Logs folder — probe every sibling that exists
// rather than guessing which one the user plays (see the architecture doc's
// "First run: prompt for API key, probe the default WoW log path plus
// `_retail_`/`_classic_`/`_classic_era_` siblings").
const CANDIDATE_ROOTS = [
  "C:\\Program Files (x86)\\World of Warcraft",
  "C:\\Program Files\\World of Warcraft",
  "/Applications/World of Warcraft",
];

const CLIENT_DIRS: Array<{ dir: string; label: string }> = [
  { dir: "_anniversary_", label: "Anniversary" },
  { dir: "_retail_", label: "Retail" },
  { dir: "_classic_", label: "Classic" },
  { dir: "_classic_era_", label: "Classic Era" },
];

/** Every existing `<root>/<client>/Logs` directory across the known install
 * roots — presented to the user as a picklist on first run, or as
 * alternatives on the Settings page. Never guesses when nothing is found;
 * the caller falls back to prompting the user to browse. */
export function detectLogDirs(): DetectedLogDir[] {
  const found: DetectedLogDir[] = [];
  for (const root of CANDIDATE_ROOTS) {
    for (const { dir, label } of CLIENT_DIRS) {
      const logsPath = path.join(root, dir, "Logs");
      if (fs.existsSync(logsPath)) {
        found.push({ path: logsPath, label });
      }
    }
  }
  return found;
}
