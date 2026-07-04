import { NavLink } from "react-router-dom";
import { ClassGlyph } from "./ui";
import { classColor } from "../lib/wow";
import { useMockLogin } from "../lib/mockAuth";

// Mock logged-in identity: matches "Ålfa", the druid seen across the sample
// matches (see lib/mockAuth). Real account auth lands later.
const MOCK_PLAYER = "Ålfa";
const MOCK_CLASS = "DRUID";

// Mirrors the mockup's left rail. Primary nav + a "MORE" group, with the active
// route highlighted in gold.
const PRIMARY = [
  { to: "/", label: "Dashboard", icon: "▣", end: true },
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
  const { loggedIn, login, logout } = useMockLogin();
  const color = classColor(MOCK_CLASS);

  return (
    <aside className="flex w-[230px] flex-shrink-0 flex-col gap-[3px] border-r border-arena-border bg-arena-panel p-[18px_14px]">
      <div className="flex items-center gap-[10px] px-2 pb-[18px] pt-[6px]">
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

      <div className="flex-1" />
      <button
        onClick={() => (loggedIn ? logout() : login(MOCK_PLAYER))}
        title={loggedIn ? "Click to log out" : "Click to log in"}
        className="flex items-center gap-[10px] rounded-[10px] border bg-arena-raised p-[11px] text-left transition-[border-color,box-shadow]"
        style={{
          borderColor: loggedIn ? color : "rgba(201,168,106,.22)",
          boxShadow: loggedIn ? `0 0 0 3px ${color}33` : "none",
        }}
      >
        <ClassGlyph cls={MOCK_CLASS} size={34} iconSize="large" />
        <div className="min-w-0">
          <div className="text-[13px] font-bold" style={{ color }}>
            {MOCK_PLAYER}
          </div>
          <div className="font-display text-[11px] text-arena-muted">
            {loggedIn ? "Logged in" : "Click to log in"}
          </div>
        </div>
      </button>
    </aside>
  );
}
