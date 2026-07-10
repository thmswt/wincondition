// Class + spec cooldown kit and presentation helpers.
//
// The Replay header shows a player's cooldown icons statically from their
// class/spec — an unused Divine Shield is still part of a Paladin's kit, it
// shouldn't disappear just because they never cast it this match. Spec is
// detected server-side (analyzer/replay.py, ARF >= 1.8, player.spec) from
// spec-signature casts/auras and narrows the kit to what that spec's talent
// tree can actually reach; CLASS_COOLDOWN_KIT is the baseline every spec has,
// SPEC_COOLDOWN_KIT adds the talent-locked spec-specific entries.
// CLASS_COOLDOWN_KIT / SPEC_COOLDOWN_KIT / SPEC_SIGNATURES / CLASS_SPECS live
// in reference/classes.json - the single source of truth also read by
// analyzer/classes.py and the Postgres classes/specs tables - regenerated
// into wow_data.generated.ts by tools/build_wow_data_ts.py.
export { CLASS_COOLDOWN_KIT, SPEC_COOLDOWN_KIT, SPEC_SIGNATURES, CLASS_SPECS } from "./wow_data.generated";
import { CLASS_COOLDOWN_KIT, SPEC_COOLDOWN_KIT, CLASS_SPECS } from "./wow_data.generated";

/** The static set of cooldown spell names a class(+spec)'s kit includes. */
export function classCooldownKit(
  className: string | null | undefined,
  specId?: string | null
): string[] {
  if (!className) return [];
  const cls = className.toUpperCase();
  const base = CLASS_COOLDOWN_KIT[cls] ?? [];
  const specKit = specId ? SPEC_COOLDOWN_KIT[cls]?.[specId] ?? [] : [];
  return [...base, ...specKit];
}

/** Display name of a spec id for a class (e.g. "restoration" -> "Restoration"); null if unknown. */
export function specDisplayName(
  className: string | null | undefined,
  specId: string | null | undefined
): string | null {
  if (!className || !specId) return null;
  const specs = CLASS_SPECS[className.toUpperCase()] ?? [];
  return specs.find((s) => s.id === specId)?.name ?? null;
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

/** Cooldown-icon sort order: offensive, defensive, cc, utility, unknown. */
export const COOLDOWN_CATEGORY_ORDER: Record<string, number> = {
  offensive: 0,
  defensive: 1,
  cc: 2,
  utility: 3,
};
