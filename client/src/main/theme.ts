/** Resolves the user's dark/light/system preference to an actual dark/light
 * value using Electron's `nativeTheme` (not the renderer's `matchMedia`) —
 * the main process needs this anyway for the native Windows/Linux
 * `titleBarOverlay`, which is drawn by the OS and can't be styled via CSS, so
 * it's the single source of truth both processes defer to. */
import { nativeTheme } from "electron";
import type { AppConfig } from "@shared/types";

export type ResolvedTheme = "dark" | "light";

export function resolveTheme(cfg: AppConfig): ResolvedTheme {
  if (cfg.theme === "system") {
    return nativeTheme.shouldUseDarkColors ? "dark" : "light";
  }
  return cfg.theme;
}

// Mirrors the arena-bg / arena-text CSS variables (src/renderer/src/index.css)
// — kept in sync manually, same convention as that file mirroring
// frontend/src/index.css.
export function backgroundColorFor(resolved: ResolvedTheme): string {
  return resolved === "dark" ? "#000000" : "#ffffff";
}

export function titleBarOverlayFor(
  resolved: ResolvedTheme
): { color: string; symbolColor: string } {
  // Both shells are radial gradients (--arena-shell-gradient, App.tsx), not
  // a flat color — an opaque overlay color would paint a visibly mismatched
  // solid box behind the window buttons, so both are transparent and let
  // the gradient show through underneath.
  return resolved === "dark"
    ? { color: "#00000000", symbolColor: "#e5e5e5" }
    : { color: "#00000000", symbolColor: "#14213d" };
}
