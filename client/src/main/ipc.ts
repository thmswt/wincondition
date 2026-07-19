import { type BrowserWindow, type OpenDialogOptions, dialog, ipcMain } from "electron";
import * as authApi from "./authApi";
import { detectLogDirs, saveConfig } from "./config";
import { resolveTheme } from "./theme";
import * as claimsApi from "./watcher/claims-api";
import * as uploader from "./watcher/uploader";
import type { AppConfig } from "@shared/types";
import type { WatcherRuntime } from "./watcher/runtime";

export function registerIpc(
  getConfig: () => AppConfig,
  setConfig: (cfg: AppConfig) => void,
  watcher: WatcherRuntime,
  getWindow: () => BrowserWindow | null
): void {
  ipcMain.handle("config:get", () => getConfig());

  ipcMain.handle("config:update", (_e, patch: Partial<AppConfig>) => {
    const next = { ...getConfig(), ...patch };
    setConfig(next);
    saveConfig(next);
    return next;
  });

  ipcMain.handle("config:detectLogDirs", () => detectLogDirs());

  ipcMain.handle("theme:getResolved", () => resolveTheme(getConfig()));

  ipcMain.handle("config:browseLogDir", async () => {
    const win = getWindow();
    const result = win
      ? await dialog.showOpenDialog(win, { properties: ["openDirectory"] })
      : await dialog.showOpenDialog({ properties: ["openDirectory"] });
    if (result.canceled || result.filePaths.length === 0) return null;
    return result.filePaths[0];
  });

  ipcMain.handle("config:browseArenaAnalyticsFile", async () => {
    const win = getWindow();
    const opts: OpenDialogOptions = {
      properties: ["openFile"],
      filters: [{ name: "Lua SavedVariables", extensions: ["lua"] }],
    };
    const result = win
      ? await dialog.showOpenDialog(win, opts)
      : await dialog.showOpenDialog(opts);
    if (result.canceled || result.filePaths.length === 0) return null;
    return result.filePaths[0];
  });

  ipcMain.handle("watcher:status", () => watcher.status());
  ipcMain.handle("watcher:uploads", () => watcher.uploadHistory());
  ipcMain.handle("matches:list", () => uploader.listMatches(getConfig()));

  ipcMain.handle("watcher:start", () => {
    watcher.start();
    return watcher.status();
  });

  ipcMain.handle("watcher:stop", () => {
    watcher.stop();
    return watcher.status();
  });

  ipcMain.handle("watcher:retry", (_e, id: string) => {
    watcher.retryUpload(id);
  });

  ipcMain.handle("auth:login", (_e, email: string, password: string) =>
    authApi.login(getConfig(), email, password)
  );

  ipcMain.handle("claim:status", () => watcher.claimStatus());
  ipcMain.handle("claim:start", () => watcher.startClaim());
  ipcMain.handle("claim:cancel", () => watcher.cancelClaim());

  ipcMain.handle("characters:list", () => claimsApi.listCharacters(getConfig()));
  ipcMain.handle("characters:setActive", (_e, characterId: string) =>
    claimsApi.setActiveCharacter(getConfig(), characterId)
  );
  ipcMain.handle("characters:unclaim", (_e, characterId: string) =>
    claimsApi.unclaimCharacter(getConfig(), characterId)
  );
}
