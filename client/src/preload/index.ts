import { contextBridge, ipcRenderer } from "electron";
import type { ArenaMindBridge, UploadRecord, WatcherStatus } from "@shared/types";

const bridge: ArenaMindBridge = {
  platform: process.platform,

  getConfig: () => ipcRenderer.invoke("config:get"),
  updateConfig: (patch) => ipcRenderer.invoke("config:update", patch),
  detectLogDirs: () => ipcRenderer.invoke("config:detectLogDirs"),
  browseForLogDir: () => ipcRenderer.invoke("config:browseLogDir"),
  browseForArenaAnalyticsFile: () => ipcRenderer.invoke("config:browseArenaAnalyticsFile"),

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
};

contextBridge.exposeInMainWorld("arenamind", bridge);
