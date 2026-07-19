import { useState } from "react";
import { actions, useCharacters, useConfig, useResolvedTheme } from "./lib/ipc";
import { ClassGlyph } from "./components/ui";
import { classColor } from "./lib/wow";
import Login from "./pages/Login";
import Watcher from "./pages/Watcher";
import Characters from "./pages/Characters";
import Settings from "./pages/Settings";

type Tab = "watcher" | "characters" | "settings";

const NAV: Array<{ id: Tab; label: string; icon: string }> = [
  { id: "watcher", label: "Watcher", icon: "▣" },
  { id: "characters", label: "Characters", icon: "⚔" },
  { id: "settings", label: "Settings", icon: "⚙" },
];

/** Mirrors the web app's Sidebar identity card exactly
 * (frontend/src/components/Sidebar.tsx: ClassGlyph + class-color border/glow
 * + a click-to-open switcher/log-out dropdown) — the one difference is the
 * "no active character" fallback: the client has no user profile (display
 * name/email) to fall back to like the web app does, only the character
 * roster, so it shows a plain "?" instead. */
function IdentityCard() {
  const [characters, refresh] = useCharacters();
  const [, updateConfig] = useConfig();
  const [open, setOpen] = useState(false);
  const active = characters.find((c) => c.isActive) ?? null;
  const color = classColor(active?.class ?? null);

  const switchTo = async (id: string) => {
    setOpen(false);
    await actions.setActiveCharacter(id);
    void refresh();
  };

  const logout = () => {
    setOpen(false);
    actions.stopWatching();
    void updateConfig({ apiKey: "" });
  };

  return (
    <div className="relative">
      {open && (
        <>
          <div className="fixed inset-0 z-10" onClick={() => setOpen(false)} />
          <div className="absolute bottom-full left-0 z-20 mb-2 w-full overflow-hidden rounded-[10px] border border-arena-border2/40 bg-arena-panel2 shadow-lg">
            {characters.length > 0 ? (
              characters.map((c) => (
                <button
                  key={c.id}
                  onClick={() => void switchTo(c.id)}
                  className={[
                    "flex w-full items-center gap-2 px-3 py-2 text-left text-[12.5px]",
                    c.isActive
                      ? "bg-arena-gold/10 text-arena-text"
                      : "text-arena-faint hover:bg-arena-raised hover:text-arena-dim",
                  ].join(" ")}
                >
                  <ClassGlyph cls={c.class} size={16} />
                  <span className="min-w-0 flex-1 truncate">{c.name}</span>
                  {c.isActive && <span className="text-arena-gold">✓</span>}
                </button>
              ))
            ) : (
              <div className="px-3 py-2 text-[12px] text-arena-faint">
                No characters claimed — claim one in the Characters tab.
              </div>
            )}
            <div className="border-t border-arena-border2/40" />
            <button
              onClick={logout}
              className="flex w-full items-center px-3 py-2 text-left text-[12.5px] text-arena-faint hover:bg-arena-raised hover:text-arena-dim"
            >
              Log out
            </button>
          </div>
        </>
      )}

      <button
        onClick={() => setOpen((o) => !o)}
        title="Switch character / log out"
        className="flex w-full items-center gap-[10px] rounded-[10px] border bg-arena-raised p-[11px] text-left transition-[border-color,box-shadow]"
        style={{
          borderColor: active ? color : "rgb(var(--arena-gold) / 0.22)",
          boxShadow: active ? `0 0 0 3px ${color}33` : "none",
        }}
      >
        <ClassGlyph cls={active?.class ?? null} size={34} iconSize="large" />
        <div className="min-w-0 flex-1">
          <div className="truncate text-[13px] font-bold" style={{ color }}>
            {active?.name ?? "?"}
          </div>
          <div className="font-display text-[11px] text-arena-muted">
            {characters.length > 1 ? "Switch character" : "Account"}
          </div>
        </div>
      </button>
    </div>
  );
}

export default function App() {
  const [tab, setTab] = useState<Tab>("watcher");
  const [config] = useConfig();
  useResolvedTheme(); // applies data-theme on <html> as a side effect

  if (!config) return null; // brief flash while the main process's config loads
  if (!config.apiKey) return <Login />;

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

          <IdentityCard />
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
