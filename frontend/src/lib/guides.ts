import type { MatchupGuide } from "../api/types";

/**
 * Exact-match lookup: the comp-specific guide for a match's bracket/comp
 * pair. No "ANY" wildcard fallback — a match only links out to a guide
 * written for its exact comps (an "ANY vs WSP" guide does not count).
 */
export function findMatchGuide(
  guides: MatchupGuide[] | undefined,
  bracket: string,
  friendlyComp: string,
  enemyComp: string
): MatchupGuide | undefined {
  return guides?.find(
    (g) =>
      g.bracket === bracket &&
      g.friendlyComp === friendlyComp &&
      g.enemyComp === enemyComp
  );
}
