import { useState } from "react";
import { NavLink } from "react-router-dom";
import { useAuth, useCharacters, useLogout, useSetActiveCharacter } from "../api/hooks";
import { ClassGlyph } from "./ui";
import { classColor } from "../lib/wow";

// Mirrors the mockup's left rail. Primary nav + a "MORE" group, with the active
// route highlighted in gold.
const PRIMARY = [
  { to: "/app", label: "Dashboard", icon: "▣", end: true },
  { to: "/matches", label: "Matches", icon: "▤" },
  { to: "/brain", label: "Brain", icon: "◈" },
];

const MORE = [
  { to: "/comps", label: "Comps", icon: "▧" },
  { to: "/drills", label: "Drills", icon: "❯" },
  { to: "/settings", label: "Settings", icon: "⚙" },
];

function Item({
  to,
  label,
  icon,
  end,
  small = false,
}: {
  to: string;
  label: string;
  icon: string;
  end?: boolean;
  small?: boolean;
}) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        [
          "flex items-center gap-3 rounded-lg px-3 font-medium",
          small ? "py-2 text-[13px]" : "py-[9px] text-[14px]",
          isActive
            ? "bg-arena-gold/10 text-arena-text"
            : "text-arena-faint hover:text-arena-dim",
        ].join(" ")
      }
    >
      <span className="w-4 text-center text-[13px]">{icon}</span>
      {label}
    </NavLink>
  );
}

export function Sidebar() {
  const { data: user } = useAuth();
  const { data: characters } = useCharacters();
  const setActive = useSetActiveCharacter();
  const logout = useLogout();
  const [switcherOpen, setSwitcherOpen] = useState(false);

  const active = characters?.find((c) => c.isActive) ?? null;
  const color = classColor(active?.class ?? null);

  return (
    <aside className="flex w-[230px] flex-shrink-0 flex-col gap-[3px] border-r border-arena-border bg-arena-panel p-[18px_14px]">
      <div className="flex items-center gap-[10px] px-2 pb-[18px] pt-[6px]">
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
            TBC · COACH
          </div>
        </div>
      </div>

      {PRIMARY.map((n) => (
        <Item key={n.to} {...n} />
      ))}

      <div className="mx-1 my-3 h-px bg-arena-border" />
      <div className="px-3 py-1 font-display text-[10px] tracking-[1.5px] text-arena-faint">
        MORE
      </div>
      {MORE.map((n) => (
        <Item key={n.to} {...n} small />
      ))}
      {user?.role === "admin" && <Item to="/admin" label="Admin" icon="⚑" small />}

      <div className="flex-1" />
      <div className="relative">
        {switcherOpen && (
          <>
            <div className="fixed inset-0 z-10" onClick={() => setSwitcherOpen(false)} />
            <div className="absolute bottom-full left-0 z-20 mb-2 w-full overflow-hidden rounded-[10px] border border-arena-border2/40 bg-arena-panel2 shadow-lg">
              {characters && characters.length > 0 ? (
                characters.map((c) => (
                  <button
                    key={c.id}
                    onClick={() => {
                      setSwitcherOpen(false);
                      if (!c.isActive) setActive.mutate(c.id);
                    }}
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
                  No characters claimed — claim one in the desktop watcher app.
                </div>
              )}
              <div className="border-t border-arena-border2/40" />
              <button
                onClick={() => {
                  setSwitcherOpen(false);
                  logout.mutate();
                }}
                className="flex w-full items-center px-3 py-2 text-left text-[12.5px] text-arena-faint hover:bg-arena-raised hover:text-arena-dim"
              >
                {logout.isPending ? "Logging out…" : "Log out"}
              </button>
            </div>
          </>
        )}

        <button
          onClick={() => setSwitcherOpen((o) => !o)}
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
              {active?.name ?? user?.displayName ?? user?.email}
            </div>
            <div className="font-display text-[11px] text-arena-muted">
              {characters && characters.length > 1 ? "Switch character" : "Account"}
            </div>
          </div>
        </button>
      </div>
    </aside>
  );
}
