/** Class colors/icons for the identity card (App.tsx) — mirrors
 * frontend/src/lib/wow.ts's classColor/classIcon/classLetter, sourced from
 * the same reference/classes.json (kept in sync manually; no shared
 * package between the two apps, same convention as components/ui.tsx's
 * header comment). Death Knight included for color parity only, same as
 * upstream — TBC has no Death Knight class. */

const CLASS_COLORS: Record<string, string> = {
  WARRIOR: "#C79C6E",
  WARLOCK: "#9482C9",
  DRUID: "#FF7D0A",
  ROGUE: "#FFF569",
  MAGE: "#69CCF0",
  PRIEST: "#FFFFFF",
  HUNTER: "#ABD473",
  SHAMAN: "#0070DE",
  PALADIN: "#F58CBA",
  DEATHKNIGHT: "#C41F3B",
};

// The addon-matchup-DB comp letter (classes.json's compLetter) - NOT simply
// the class name's first letter, since e.g. Warrior and Warlock would
// otherwise collide on "W". Used as the icon fallback glyph too, so it stays
// visually consistent with comp codes shown elsewhere in this app family.
const CLASS_LETTER: Record<string, string> = {
  WARRIOR: "W",
  WARLOCK: "L",
  DRUID: "D",
  ROGUE: "R",
  MAGE: "M",
  PRIEST: "P",
  HUNTER: "H",
  SHAMAN: "S",
  PALADIN: "A",
  DEATHKNIGHT: "K",
};

const CLASS_ICONS: Record<string, string> = {
  WARRIOR: "classicon_warrior",
  WARLOCK: "classicon_warlock",
  DRUID: "classicon_druid",
  ROGUE: "classicon_rogue",
  MAGE: "classicon_mage",
  PRIEST: "classicon_priest",
  HUNTER: "classicon_hunter",
  SHAMAN: "classicon_shaman",
  PALADIN: "classicon_paladin",
  DEATHKNIGHT: "classicon_deathknight",
};

export function classColor(cls: string | null | undefined): string {
  if (!cls) return "#ad9670";
  return CLASS_COLORS[cls.toUpperCase()] ?? "#ad9670";
}

export function classIcon(cls: string | null | undefined): string | null {
  if (!cls) return null;
  return CLASS_ICONS[cls.toUpperCase()] ?? null;
}

export function classLetter(cls: string | null | undefined): string {
  if (!cls) return "?";
  return CLASS_LETTER[cls.toUpperCase()] ?? cls[0]?.toUpperCase() ?? "?";
}

export type IconSize = "small" | "medium" | "large";

/** Wowhead's icon CDN — same convention as frontend/src/lib/icons.ts. */
export function iconUrl(icon: string | null | undefined, size: IconSize = "medium"): string {
  const name = icon || "inv_misc_questionmark";
  return `https://wow.zamimg.com/images/wow/icons/${size}/${name}.jpg`;
}
