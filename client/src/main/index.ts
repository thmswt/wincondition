import { app, BrowserWindow, Notification } from "electron";
import { DEFAULT_CONFIG, loadConfig, saveConfig } from "./config";
import { registerIpc } from "./ipc";
import { AppTray } from "./tray";
import { createMainWindow } from "./windows";
import { WatcherRuntime } from "./watcher/runtime";
import type { AppConfig, ClaimSession, UploadRecord, WatcherStatus } from "@shared/types";

// Electron's default unhandled-rejection/exception behavior can terminate the
// whole process with no visible message in some terminal setups — print the
// real error instead of a silent "window flashes and vanishes".
process.on("uncaughtException", (err) => {
  console.error("[main] uncaughtException:", err);
});
process.on("unhandledRejection", (err) => {
  console.error("[main] unhandledRejection:", err);
});

// A single desktop client instance per machine — a second launch just
// focuses the existing window instead of tailing the log file twice.
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
  process.exit(0);
}

// Placeholder only — real config (with the API key decrypted via
// safeStorage) is loaded inside app.whenReady() below, since safeStorage
// throws if called before the app is ready. Nothing before that point reads
// through getConfig(), so this is never actually observed.
let currentConfig: AppConfig = DEFAULT_CONFIG;
const getConfig = (): AppConfig => currentConfig;
const setConfig = (cfg: AppConfig): void => {
  currentConfig = cfg;
};

const watcher = new WatcherRuntime(getConfig);

let mainWindow: BrowserWindow | null = null;
let tray: AppTray | null = null;
let isQuitting = false;

function broadcastStatus(status: WatcherStatus): void {
  tray?.update(status.state);
  mainWindow?.webContents.send("watcher:status-changed", status);
}

function broadcastUploads(uploads: UploadRecord[]): void {
  mainWindow?.webContents.send("watcher:uploads-changed", uploads);
}

function broadcastClaim(session: ClaimSession | null): void {
  mainWindow?.webContents.send("claim:status-changed", session);
}

function notifyUploadResult(record: UploadRecord): void {
  if (!getConfig().notifyOnUpload || !Notification.isSupported()) return;
  const ok = record.status === "success";
  new Notification({
    title: ok ? "Match uploaded" : "Match upload failed",
    body: ok
      ? `${record.map} — sent to ArenaMind`
      : `${record.map} — ${record.error ?? "will retry automatically"}`,
    silent: !ok,
  }).show();
}

function showMainWindow(): void {
  if (!mainWindow || mainWindow.isDestroyed()) {
    mainWindow = createMainWindow();
    mainWindow.on("close", (event) => {
      if (isQuitting || !getConfig().minimizeToTray) return;
      event.preventDefault();
      mainWindow?.hide();
    });
  }
  mainWindow.show();
  mainWindow.focus();
}

app.on("second-instance", () => showMainWindow());

app.whenReady().then(() => {
  currentConfig = loadConfig();
  saveConfig(currentConfig); // ensure config.json exists / migrates to encrypted form on first run

  watcher.on("status", broadcastStatus);
  watcher.on("uploads", broadcastUploads);
  watcher.on("upload-result", notifyUploadResult);
  watcher.on("claim", broadcastClaim);

  registerIpc(getConfig, setConfig, watcher, () => mainWindow);

  tray = new AppTray({
    onOpen: showMainWindow,
    onToggleWatch: () => {
      if (watcher.status().state === "offline") watcher.start();
      else watcher.stop();
    },
    onQuit: () => {
      isQuitting = true;
      app.quit();
    },
  });

  showMainWindow();

  if (currentConfig.autoStart && currentConfig.apiKey) {
    watcher.start();
  }
});

app.on("before-quit", () => {
  isQuitting = true;
});

// Config changes made from Settings should immediately affect the running
// watcher (poll interval, log dir, ...) without a restart — ipc.ts's
// config:update handler already mutates `currentConfig` in place via
// setConfig(), and WatcherRuntime reads getConfig() fresh on every tick, so
// no extra wiring is needed here.

app.on("window-all-closed", () => {
  // Stay resident in the tray on every platform — closing the window isn't
  // "quit" for a background watcher app (macOS's usual dock-icon convention
  // doesn't apply; this app has no dock icon workflow to preserve).
});

app.on("activate", () => showMainWindow());
