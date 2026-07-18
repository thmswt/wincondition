/**
 * Tray + status menu — Electron's built-in Tray/Menu API needs no extra
 * native dependency to bundle (unlike Python's pystray+Pillow), per
 * docs/history/remote_client_architecture.md §4.
 */

import { app, Menu, Tray, nativeImage } from "electron";
import path from "node:path";
import type { WatcherState } from "@shared/types";

const ICONS: Record<WatcherState, string> = {
  offline: "tray-offline.png",
  online: "tray-online.png",
  recording: "tray-recording.png",
};

const LABELS: Record<WatcherState, string> = {
  offline: "Watcher stopped",
  online: "Watching — no arena in progress",
  recording: "Recording an arena match",
};

function iconFor(state: WatcherState) {
  const base = app.isPackaged
    ? path.join(process.resourcesPath, "build")
    : path.join(__dirname, "../../build");
  return nativeImage.createFromPath(path.join(base, ICONS[state]));
}

export interface TrayCallbacks {
  onOpen: () => void;
  onToggleWatch: () => void;
  onQuit: () => void;
}

export class AppTray {
  private tray: Tray;
  private state: WatcherState = "offline";

  constructor(private cb: TrayCallbacks) {
    this.tray = new Tray(iconFor("offline"));
    this.tray.setToolTip("WinCondition Watcher — stopped");
    this.tray.on("click", () => this.cb.onOpen());
    this.render();
  }

  update(state: WatcherState): void {
    this.state = state;
    this.tray.setImage(iconFor(state));
    this.tray.setToolTip(`WinCondition Watcher — ${LABELS[state]}`);
    this.render();
  }

  private render(): void {
    const menu = Menu.buildFromTemplate([
      { label: LABELS[this.state], enabled: false },
      { type: "separator" },
      {
        label: this.state === "offline" ? "Start watcher" : "Stop watcher",
        click: () => this.cb.onToggleWatch(),
      },
      { label: "Open Settings", click: () => this.cb.onOpen() },
      { type: "separator" },
      { label: "Quit", click: () => this.cb.onQuit() },
    ]);
    this.tray.setContextMenu(menu);
  }

  destroy(): void {
    this.tray.destroy();
  }
}
