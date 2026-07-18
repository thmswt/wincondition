import { BrowserWindow, session, shell } from "electron";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { backgroundColorFor, titleBarOverlayFor, type ResolvedTheme } from "./theme";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// Only applied to the packaged file:// build (see createMainWindow below) —
// Vite's dev-mode HMR client needs 'unsafe-eval' and connects over
// http://localhost, so this would silently blank-screen `npm run dev`
// (no console error, since the meta-tag equivalent of this fails the same
// way) if applied there too.
const PROD_CSP =
  "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; " +
  "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src *";

// Purely the native control cluster's own size — the renderer no longer
// reserves/colors any matching strip (App.tsx just makes its sidebar header
// row draggable), since the OS draws these on top of whatever's there
// regardless of what height we pick here.
const TITLEBAR_HEIGHT = 32;

export function createMainWindow(resolvedTheme: ResolvedTheme): BrowserWindow {
  const win = new BrowserWindow({
    width: 1180,
    height: 760,
    minWidth: 900,
    minHeight: 600,
    show: false,
    autoHideMenuBar: true,
    backgroundColor: backgroundColorFor(resolvedTheme),
    title: "WinCondition Watcher",
    // No native title bar — App.tsx marks its sidebar header row draggable
    // via `-webkit-app-region: drag` instead; the OS still independently
    // owns and draws the actual minimize/maximize/close buttons on top of
    // whatever the renderer shows underneath. macOS gets its traffic lights
    // positioned near the top-left; Windows/Linux get titleBarOverlay for
    // the same effect (unsupported there without it — the window would have
    // no controls at all).
    titleBarStyle: "hidden",
    trafficLightPosition: { x: 14, y: (TITLEBAR_HEIGHT - 12) / 2 },
    ...(process.platform !== "darwin" && {
      // Colored to match arena-bg — this cluster renders in the window's
      // top-right corner, over the main-content column rather than the
      // sidebar. Re-applied at runtime via win.setTitleBarOverlay() when the
      // theme changes (see main/index.ts's applyTheme()).
      titleBarOverlay: {
        ...titleBarOverlayFor(resolvedTheme),
        height: TITLEBAR_HEIGHT,
      },
    }),
    webPreferences: {
      // electron-vite forces the preload build to ESM (.mjs) since this
      // package.json declares "type": "module" — .js here would be main's
      // extension, not preload's, and fails to load silently (window stays
      // blank, window.wincondition is never defined).
      preload: path.join(__dirname, "../preload/index.mjs"),
      sandbox: false,
      contextIsolation: true,
    },
  });

  win.on("ready-to-show", () => win.show());

  // Any target="_blank"/window.open() link opens in the OS browser, never a
  // second Electron window.
  win.webContents.setWindowOpenHandler((details) => {
    void shell.openExternal(details.url);
    return { action: "deny" };
  });

  if (process.env.ELECTRON_RENDERER_URL) {
    void win.loadURL(process.env.ELECTRON_RENDERER_URL);
  } else {
    session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
      callback({
        responseHeaders: {
          ...details.responseHeaders,
          "Content-Security-Policy": [PROD_CSP],
        },
      });
    });
    void win.loadFile(path.join(__dirname, "../renderer/index.html"));
  }

  return win;
}
