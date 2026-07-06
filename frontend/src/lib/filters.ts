// Match-history filter logic, kept out of the component so the derivation +
// predicate are testable and the UI stays declarative. Mirrors the mockup's
// filter bar (Bracket / Outcome / Season / Map), but options are derived from
// the matches actually loaded rather than hardcoded.
import type { MatchSummary } from "../api/types";
import { matchOutcome } from "./wow";

export const ALL = "All";

export interface MatchFilters {
  bracket: string;
  outcome: string;
  season: string;
  map: string;
  review: string;
}

export const EMPTY_FILTERS: MatchFilters = {
  bracket: ALL,
  outcome: ALL,
  season: ALL,
  map: ALL,
  review: ALL,
};

const FLAGGED = "Flagged";

/** Compact map label, e.g. "Ruins of Lordaeron" -> "Ruins" (matches the mockup). */
export function mapKey(map: string): string {
  return map.split(/[\s']/)[0] || map;
}

/** "Season" isn't in the ARF yet (no match date); reads an optional field if present. */
function seasonOf(m: MatchSummary): string | undefined {
  return (m as MatchSummary & { season?: string }).season;
}

function distinct(values: (string | undefined)[]): string[] {
  return [...new Set(values.filter((v): v is string => !!v))].sort();
}

/** Build the chip options for each filter row from the loaded matches. */
export function deriveOptions(matches: MatchSummary[]) {
  return {
    bracket: [ALL, ...distinct(matches.map((m) => m.bracket))],
    outcome: [ALL, "Wins", "Losses"],
    season: [ALL, ...distinct(matches.map(seasonOf))],
    map: [ALL, ...distinct(matches.map((m) => mapKey(m.map)))],
    review: [ALL, FLAGGED],
  };
}

export function applyFilters(
  matches: MatchSummary[],
  f: MatchFilters
): MatchSummary[] {
  return matches.filter(
    (m) =>
      (f.bracket === ALL || m.bracket === f.bracket) &&
      (f.outcome === ALL ||
        (f.outcome === "Wins"
          ? matchOutcome(m.winner) === "win"
          : matchOutcome(m.winner) === "loss")) &&
      (f.season === ALL || seasonOf(m) === f.season) &&
      (f.map === ALL || mapKey(m.map) === f.map) &&
      (f.review === ALL || m.flagged)
  );
}
