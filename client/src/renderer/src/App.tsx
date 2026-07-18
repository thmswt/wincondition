import { useState } from "react";
import { useResolvedTheme, useWatcherStatus } from "./lib/ipc";
import { StatusDot } from "./components/ui";
import Watcher from "./pages/Watcher";
import Characters from "./pages/Characters";
import Settings from "./pages/Settings";

type Tab = "watcher" | "characters" | "settings";

const NAV: Array<{ id: Tab; label: string; icon: string }> = [
  { id: "watcher", label: "Watcher", icon: "▣" },
  { id: "characters", label: "Characters", icon: "⚔" },
  { id: "settings", label: "Settings", icon: "⚙" },
];

export default function App() {
  const [tab, setTab] = useState<Tab>("watcher");
  const status = useWatcherStatus();
  useResolvedTheme(); // applies data-theme on <html> as a side effect

  return (
    <div
      className="flex h-screen overflow-hidden text-arena-text"
      style={{ background: "var(--arena-shell-gradient)" }}
    >
      <aside className="flex w-[220px] flex-shrink-0 flex-col border-r border-arena-border bg-arena-panel">
        {/* No native title bar (main/windows.ts: titleBarStyle "hidden") —
            this strip and its twin atop `main` below are what make the
            window draggable, via `-webkit-app-region: drag`. Both match
            TITLEBAR_HEIGHT in main/windows.ts so the whole top edge of the
            window is one continuous drag region. The OS still draws its own
            minimize/maximize/close buttons on top of the window
            independently of anything rendered here (Windows/Linux's
            titleBarOverlay, macOS's traffic lights), so no extra space is
            reserved for them. */}
        <div className="h-8 flex-none" style={{ WebkitAppRegion: "drag" }} />
        <div className="flex flex-1 flex-col gap-[3px] px-[14px] pb-[18px]">
          <div className="flex items-center gap-[10px] px-2 pb-[18px]">
            <div
              className="flex h-8 w-8 items-center justify-center rounded-lg text-[17px] font-extrabold text-[#000000]"
              style={{
                background: "linear-gradient(135deg,#fca311,#8a5909)",
                boxShadow: "0 0 18px rgba(252,163,17,0.35)",
              }}
            >
              W
            </div>
            <div>
              <div className="text-[15px] font-extrabold tracking-[0.5px]">
                WIN<span className="text-arena-gold">CONDITION</span>
              </div>
              <div className="font-display text-[10px] tracking-[2px] text-arena-faint">
                WATCHER
              </div>
            </div>
          </div>

          {NAV.map((n) => (
            <button
              key={n.id}
              onClick={() => setTab(n.id)}
              className={[
                "flex items-center gap-3 rounded-lg px-3 py-[9px] text-left text-[14px] font-medium",
                tab === n.id
                  ? "bg-arena-gold/10 text-arena-text"
                  : "text-arena-faint hover:text-arena-dim",
              ].join(" ")}
            >
              <span className="w-4 text-center text-[13px]">{n.icon}</span>
              {n.label}
            </button>
          ))}

          <div className="flex-1" />

          <div className="flex items-center gap-[10px] rounded-[10px] border border-arena-border2/40 bg-arena-raised p-[11px]">
            <StatusDot kind={status?.state ?? "offline"} pulse={status?.state === "recording"} />
            <div className="min-w-0">
              <div className="truncate text-[12.5px] font-bold capitalize">
                {status?.state ?? "…"}
              </div>
              <div className="font-display text-[10.5px] text-arena-muted">
                v{__APP_VERSION__}
              </div>
            </div>
          </div>
        </div>
      </aside>

      <main className="flex flex-1 flex-col overflow-hidden">
        <div className="h-8 flex-none" style={{ WebkitAppRegion: "drag" }} />
        <div className="min-h-0 flex-1">
          {tab === "watcher" ? (
            <Watcher />
          ) : tab === "characters" ? (
            <Characters />
          ) : (
            <Settings />
          )}
        </div>
      </main>
    </div>
  );
}
