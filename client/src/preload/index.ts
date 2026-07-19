import { contextBridge, ipcRenderer } from "electron";
import type {
  WinConditionBridge,
  AppConfig,
  ClaimSession,
  ResolvedTheme,
  UploadRecord,
  WatcherStatus,
} from "@shared/types";

const bridge: WinConditionBridge = {
  platform: process.platform,

  getConfig: () => ipcRenderer.invoke("config:get"),
  updateConfig: (patch) => ipcRenderer.invoke("config:update", patch),
  onConfigChanged: (cb) => {
    const listener = (_event: Electron.IpcRendererEvent, config: AppConfig) => cb(config);
    ipcRenderer.on("config:changed", listener);
    return () => ipcRenderer.removeListener("config:changed", listener);
  },
  loginWithPassword: (email, password) => ipcRenderer.invoke("auth:login", email, password),
  detectLogDirs: () => ipcRenderer.invoke("config:detectLogDirs"),
  browseForLogDir: () => ipcRenderer.invoke("config:browseLogDir"),
  browseForArenaAnalyticsFile: () => ipcRenderer.invoke("config:browseArenaAnalyticsFile"),

  getResolvedTheme: () => ipcRenderer.invoke("theme:getResolved"),
  onThemeResolved: (cb) => {
    const listener = (_event: Electron.IpcRendererEvent, resolved: ResolvedTheme) => cb(resolved);
    ipcRenderer.on("theme:resolved-changed", listener);
    return () => ipcRenderer.removeListener("theme:resolved-changed", listener);
  },

  getStatus: () => ipcRenderer.invoke("watcher:status"),
  getUploads: () => ipcRenderer.invoke("watcher:uploads"),
  startWatching: () => ipcRenderer.invoke("watcher:start"),
  stopWatching: () => ipcRenderer.invoke("watcher:stop"),
  retryUpload: (id) => ipcRenderer.invoke("watcher:retry", id),

  onStatus: (cb) => {
    const listener = (_event: Electron.IpcRendererEvent, status: WatcherStatus) => cb(status);
    ipcRenderer.on("watcher:status-changed", listener);
    return () => ipcRenderer.removeListener("watcher:status-changed", listener);
  },
  onUploads: (cb) => {
    const listener = (_event: Electron.IpcRendererEvent, uploads: UploadRecord[]) => cb(uploads);
    ipcRenderer.on("watcher:uploads-changed", listener);
    return () => ipcRenderer.removeListener("watcher:uploads-changed", listener);
  },

  getClaimStatus: () => ipcRenderer.invoke("claim:status"),
  startClaim: () => ipcRenderer.invoke("claim:start"),
  cancelClaim: () => ipcRenderer.invoke("claim:cancel"),
  onClaimStatus: (cb) => {
    const listener = (_event: Electron.IpcRendererEvent, session: ClaimSession | null) => cb(session);
    ipcRenderer.on("claim:status-changed", listener);
    return () => ipcRenderer.removeListener("claim:status-changed", listener);
  },
  listMatches: () => ipcRenderer.invoke("matches:list"),

  listCharacters: () => ipcRenderer.invoke("characters:list"),
  setActiveCharacter: (characterId) => ipcRenderer.invoke("characters:setActive", characterId),
  unclaimCharacter: (characterId) => ipcRenderer.invoke("characters:unclaim", characterId),
};

contextBridge.exposeInMainWorld("wincondition", bridge);
