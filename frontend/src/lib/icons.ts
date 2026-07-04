// Spell icon URLs (Wowhead's CDN) + magic-school colors. Icon names come from
// spells.json's `icon` field, e.g. "spell_nature_earthbind". Size picks the CDN
// resolution: "small" (18px) for auras under the health bars, "medium" (36px)
// inside the timeline matrix.
export type IconSize = "small" | "medium" | "large";

export function iconUrl(
  icon: string | null | undefined,
  size: IconSize = "medium"
): string {
  const name = icon || "inv_misc_questionmark";
  return `https://wow.zamimg.com/images/wow/icons/${size}/${name}.jpg`;
}

// Approximate in-game spell-school colors, used for the icon border tint.
const SCHOOL_COLORS: Record<string, string> = {
  Physical: "#C79C6E",
  Holy: "#FFE680",
  Fire: "#FF8000",
  Nature: "#4DC34D",
  Frost: "#69CCF0",
  Shadow: "#9482C9",
  Arcane: "#C77DFF",
};

/** Border color for a (possibly multi-) school string; falls back to a dim edge. */
export function schoolColor(school: string | null | undefined): string {
  if (!school) return "#5a4528";
  for (const key of Object.keys(SCHOOL_COLORS)) {
    if (school.includes(key)) return SCHOOL_COLORS[key];
  }
  return "#5a4528";
}
