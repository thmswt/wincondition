// WoW class presentation helpers — canonical class colors, single-letter comp
// glyphs (matching the addon's matchup-DB letters, e.g. WARLOCK -> L), and small
// formatters. Kept in one place so every view renders classes identically.
//
// CLASS_COLORS/CLASS_LETTER/CLASS_ICONS live in reference/classes.json -
// the single source of truth also read by analyzer/classes.py and the
// Postgres classes/specs tables - and are regenerated into
// wow_data.generated.ts by tools/build_wow_data_ts.py. Re-exported here so
// every existing call site (classColor, classLetter, ...) needs no changes.
export { CLASS_COLORS, CLASS_LETTER, CLASS_ICONS } from "./wow_data.generated";
import { CLASS_COLORS, CLASS_LETTER, CLASS_ICONS } from "./wow_data.generated";

export function classColor(cls: string | null | undefined): string {
  if (!cls) return "#ad9670";
  return CLASS_COLORS[cls.toUpperCase()] ?? "#ad9670";
}

export function classLetter(cls: string | null | undefined): string {
  if (!cls) return "?";
  return CLASS_LETTER[cls.toUpperCase()] ?? cls[0]?.toUpperCase() ?? "?";
}

/** Wowhead class icon name (e.g. "classicon_warrior"), or null if unknown. */
export function classIcon(cls: string | null | undefined): string | null {
  if (!cls) return null;
  return CLASS_ICONS[cls.toUpperCase()] ?? null;
}

/** Full icon URL for a faction crest (ARF >= 1.9, ArenaAnalytics-derived —
 * see api/types.ts's Player.faction), or null if unknown/not enriched. */
export function factionIcon(faction: string | null | undefined): string | null {
  if (faction === "Alliance") return "https://wow.zamimg.com/images/icons/alliance.png";
  if (faction === "Horde") return "https://wow.zamimg.com/images/icons/horde.png";
  return null;
}

const LETTER_TO_CLASS: Record<string, string> = Object.fromEntries(
  Object.entries(CLASS_LETTER).map(([cls, letter]) => [letter, cls])
);

const titleCase = (s: string) => s.charAt(0) + s.slice(1).toLowerCase();

/**
 * A comp letter code (e.g. "RMP") -> ordered Title-Case class names
 * (["Rogue","Mage","Priest"]), matching the addon's kill_order convention.
 * Letters that don't resolve to a known class are skipped.
 */
export function classesFromComp(comp: string | null | undefined): string[] {
  if (!comp) return [];
  return [...comp.toUpperCase()]
    .map((ch) => LETTER_TO_CLASS[ch])
    .filter((cls): cls is string => !!cls)
    .map(titleCase);
}

const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

/**
 * Short match date label from ISO "YYYY-MM-DD" (+ optional "HH:MM"), e.g.
 * "Jun 23 · 19:19". Parses the parts directly to avoid timezone shifting.
 */
export function matchDate(
  date: string | null | undefined,
  time?: string | null
): string {
  if (!date) return "—";
  const [, m, d] = date.split("-").map(Number);
  const label = m && d ? `${MONTHS[m - 1]} ${d}` : date;
  return time ? `${label} · ${time}` : label;
}

/** Seconds -> "M:SS" arena clock. */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}

/** Resource-bar color by power type: mana=blue, rage=red, energy=yellow. */
export function powerColor(type: string | undefined): string {
  switch (type) {
    case "rage":
      return "#c0392b";
    case "energy":
      return "#f1c40f";
    case "focus":
      return "#e08c3b";
    case "runic":
      return "#3fc7c7";
    default:
      return "#3b6cc4"; // mana
  }
}

export function severityColor(sev: string): string {
  switch (sev) {
    case "high":
      return "rgb(var(--arena-bad))";
    case "medium":
      return "rgb(var(--arena-warn))";
    default:
      return "rgb(var(--arena-muted))";
  }
}

export type MatchOutcome = "win" | "loss" | "unknown";

/**
 * Outcome for the friendly team. winner is "Friendly"/"Enemy"/"Unknown" in
 * the ARF — "Unknown" means the analyzer couldn't confirm either team wiped
 * (e.g. an ambiguous/truncated log), and must not be treated as a loss.
 */
export function matchOutcome(winner: string): MatchOutcome {
  switch (winner?.toLowerCase()) {
    case "friendly":
      return "win";
    case "enemy":
      return "loss";
    default:
      return "unknown";
  }
}

/** Did the friendly team win? */
export function isWin(winner: string): boolean {
  return matchOutcome(winner) === "win";
}

const OUTCOME_STYLE: Record<
  MatchOutcome,
  { label: string; title: string; color: string; background: string }
> = {
  win: { label: "W", title: "Win", color: "#6fae4f", background: "rgba(111,174,79,0.14)" },
  loss: { label: "L", title: "Loss", color: "#c0392b", background: "rgba(192,57,43,0.14)" },
  unknown: {
    label: "U",
    title: "Unknown — the analyzer couldn't confirm which team wiped",
    color: "#ad9670",
    background: "rgba(173,150,112,0.14)",
  },
};

/** Badge styling for a match outcome — shared across the match list/detail/dashboard. */
export function outcomeBadge(winner: string) {
  return OUTCOME_STYLE[matchOutcome(winner)];
}

/**
 * ironforge.pro profile URL for a player on the Anniversary client, or null
 * if we don't know their realm. `server` (Player.server) is "Realm[-Region]"
 * parsed off the combat log's "Name-Realm-Region" suffix — same-realm arenas
 * carry no suffix at all, so `server` is null there and no link can be built.
 * Only the realm segment (before any "-Region") is used, matching
 * ironforge.pro's URL shape (e.g. ".../player/Thunderstrike/Ålfa", not
 * ".../player/Thunderstrike-EU/Ålfa").
 */
export function ironforgeUrl(
  name: string,
  server: string | null | undefined
): string | null {
  if (!server) return null;
  const realm = server.split("-")[0];
  return `https://ironforge.pro/anniversary/player/${realm}/${encodeURIComponent(name)}`;
}
