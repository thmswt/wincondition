// Class + spec inference and the static "expected cooldown kit" per class.
//
// The Replay header shows a player's cooldown icons statically from their
// class — an unused Divine Shield is still part of a Paladin's kit, it
// shouldn't disappear just because they never cast it this match. Spec is
// inferred from unambiguous signature casts (capstone shapeshift forms,
// well-known talent-locked abilities) and shown as a label.
//
// The kit below is class-wide, not yet narrowed per spec: confidently gating
// individual cooldowns by exact TBC talent placement is a separate curation
// effort. `inferSpec` exists now so a future pass can key off it once that
// per-spec breakdown is curated.
// CLASS_COOLDOWN_KIT / SPEC_SIGNATURES / CLASS_SPECS live in
// reference/classes.json - the single source of truth also read by
// analyzer/classes.py and the Postgres classes/specs tables - regenerated
// into wow_data.generated.ts by tools/build_wow_data_ts.py.
export { CLASS_COOLDOWN_KIT, SPEC_SIGNATURES, CLASS_SPECS } from "./wow_data.generated";
import { CLASS_COOLDOWN_KIT, SPEC_SIGNATURES, CLASS_SPECS } from "./wow_data.generated";

/** The static set of cooldown spell names a class's kit includes. */
export function classCooldownKit(className: string | null | undefined): string[] {
  if (!className) return [];
  return CLASS_COOLDOWN_KIT[className.toUpperCase()] ?? [];
}

/** Icon of a spec's defining spell (e.g. Restoration Druid -> Tree of
 * Form's icon), matched case-insensitively by spec display name; null if
 * the class or spec isn't found. */
export function specIcon(
  className: string | null | undefined,
  specName: string | null | undefined
): string | null {
  if (!className || !specName) return null;
  const specs = CLASS_SPECS[className.toUpperCase()] ?? [];
  const match = specs.find(
    (s) => s.name.toLowerCase() === specName.toLowerCase()
  );
  return match?.icon ?? null;
}

/** Best-effort spec label from a player's cast list; null if no signal fired. */
export function inferSpec(
  className: string | null | undefined,
  casts: { spell: string }[]
): string | null {
  if (!className) return null;
  const cls = className.toUpperCase();
  for (const c of casts) {
    const sig = SPEC_SIGNATURES[c.spell.toLowerCase()];
    if (sig && sig.class === cls) return sig.spec;
  }
  return null;
}

/** Cooldown-icon sort order: offensive, defensive, cc, utility, unknown. */
export const COOLDOWN_CATEGORY_ORDER: Record<string, number> = {
  offensive: 0,
  defensive: 1,
  cc: 2,
  utility: 3,
};
