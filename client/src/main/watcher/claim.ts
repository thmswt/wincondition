/**
 * Detects which combat-log unit is the local player, live, with certainty -
 * the mechanism the character-claim flow relies on (see
 * client/src/renderer/src/pages/Characters.tsx).
 *
 * Every combat-log event's unit-flags field carries a
 * COMBATLOG_OBJECT_AFFILIATION_MINE bit (0x1), set only on units the local
 * WoW client itself controls - not even a same-party ally, which carries 0x2
 * instead (see CLAUDE.md's "Combat log format notes"; `analyzer/parser.py`
 * defines the equivalent `FLAG_AFFILIATION_MINE` but nothing previously
 * consumed it). So: the first player-type unit seen with that bit set *is*
 * the account holder's character - no typed name/realm, no risk of matching
 * a teammate instead.
 *
 * Deliberately independent of `segmenter.ts`'s `MatchSegmenter` - detection
 * doesn't need arena-state tracking, just one flagged line, in or out of a
 * match (per the "any combat-log activity" decision - see the plan this
 * shipped under).
 */

import { quickParse } from "./parser";

// Object flags we need (mirror analyzer/parser.py / segmenter.ts).
const FLAG_PLAYER = 0x400;
const FLAG_MINE = 0x1;

export interface DetectedCharacter {
  guid: string;
  name: string;
}

function flagsOf(token: string | undefined): number {
  if (!token || !token.startsWith("0x")) return 0;
  const n = parseInt(token, 16);
  return Number.isNaN(n) ? 0 : n;
}

export class ClaimDetector {
  private found: DetectedCharacter | null = null;

  get detected(): DetectedCharacter | null {
    return this.found;
  }

  /** Feed one raw combat-log line. Returns the detected character the first
   * time a MINE-flagged player unit is seen; null on every call before and
   * after that (idempotent — the caller should stop feeding once this
   * returns non-null, but a stray extra call is harmless). */
  feed(line: string): DetectedCharacter | null {
    if (this.found) return null;
    const parsed = quickParse(line);
    if (parsed === null) return null;
    const { fields } = parsed;
    if (fields.length < 8) return null;

    const src = this.mineUnit(fields[1], fields[2], fields[3]);
    if (src) {
      this.found = src;
      return src;
    }
    const dst = this.mineUnit(fields[5], fields[6], fields[7]);
    if (dst) {
      this.found = dst;
      return dst;
    }
    return null;
  }

  private mineUnit(
    guid: string | undefined,
    name: string | undefined,
    flagToken: string | undefined
  ): DetectedCharacter | null {
    if (!guid || !guid.startsWith("Player-") || !name) return null;
    const flags = flagsOf(flagToken);
    if (!(flags & FLAG_PLAYER) || !(flags & FLAG_MINE)) return null;
    return { guid, name };
  }
}
