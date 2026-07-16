import { useState } from "react";
import { useWatcherStatus } from "./lib/ipc";
import { StatusDot } from "./components/ui";
import Watcher from "./pages/Watcher";
import Settings from "./pages/Settings";

type Tab = "watcher" | "settings";

const NAV: Array<{ id: Tab; label: string; icon: string }> = [
  { id: "watcher", label: "Watcher", icon: "▣" },
  { id: "settings", label: "Settings", icon: "⚙" },
];

export default function App() {
  const [tab, setTab] = useState<Tab>("watcher");
  const status = useWatcherStatus();

  return (
    <div className="flex h-screen overflow-hidden bg-arena-bg text-arena-text">
      <aside className="flex w-[220px] flex-shrink-0 flex-col gap-[3px] border-r border-arena-border bg-arena-panel p-[18px_14px]">
        {/* No native title bar (main/windows.ts: titleBarStyle "hidden") —
            this row is what makes the window draggable, via
            `-webkit-app-region: drag`. The OS still draws its own
            minimize/maximize/close buttons on top of the window
            independently of anything rendered here (Windows/Linux's
            titleBarOverlay, macOS's traffic lights), so no reserved
            height/space is needed for them. */}
        <div
          className="flex items-center gap-[10px] px-2 pb-[18px] pt-[6px]"
          style={{ WebkitAppRegion: "drag" }}
        >
          <div
            className="flex h-8 w-8 items-center justify-center rounded-lg text-[17px] font-extrabold text-[#1c1206]"
            style={{
              background: "linear-gradient(135deg,#d9b15a,#7a5d28)",
              boxShadow: "0 0 18px rgba(217,177,90,0.35)",
            }}
          >
            A
          </div>
          <div>
            <div className="text-[15px] font-extrabold tracking-[0.5px]">
              ARENA<span className="text-arena-gold">MIND</span>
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
      </aside>

      <main className="flex-1 overflow-hidden">
        {tab === "watcher" ? <Watcher /> : <Settings />}
      </main>
    </div>
  );
}
