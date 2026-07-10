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
  /** Exact comp-letter code (e.g. "LD", "RR"); ALL means unfiltered. */
  friendlyComp: string;
  enemyComp: string;
  /** ISO "YYYY-MM-DD", inclusive; "" means unbounded on that side. */
  dateFrom: string;
  dateTo: string;
}

export const EMPTY_FILTERS: MatchFilters = {
  bracket: ALL,
  outcome: ALL,
  season: ALL,
  map: ALL,
  review: ALL,
  friendlyComp: ALL,
  enemyComp: ALL,
  dateFrom: "",
  dateTo: "",
};

/** A comp-code dropdown option, annotated with how many loaded matches have it. */
export interface CompOption {
  value: string;
  count: number;
}

const FLAGGED = "Flagged";

/** Local-calendar-day ISO string (not UTC, so "today" matches the user's
 * wall clock the way match dates are already displayed elsewhere, e.g.
 * `matchDate` in wow.ts). */
function isoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

/** Default match-history filters: last 7 days (today and the 6 before it). */
export function defaultMatchFilters(): MatchFilters {
  const to = new Date();
  const from = new Date();
  from.setDate(to.getDate() - 6);
  return { ...EMPTY_FILTERS, dateFrom: isoDate(from), dateTo: isoDate(to) };
}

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

/** Distinct values with how often each appears, most-common first (ties
 * broken alphabetically) — the comp-code dropdowns are populated from this
 * so the comps you actually face most often float to the top. */
function countedOptions(values: (string | undefined)[]): CompOption[] {
  const counts = new Map<string, number>();
  for (const v of values) {
    if (!v) continue;
    counts.set(v, (counts.get(v) ?? 0) + 1);
  }
  return [...counts.entries()]
    .map(([value, count]) => ({ value, count }))
    .sort((a, b) => b.count - a.count || a.value.localeCompare(b.value));
}

/** Build the chip options for each filter row from the loaded matches. */
export function deriveOptions(matches: MatchSummary[]) {
  return {
    bracket: [ALL, ...distinct(matches.map((m) => m.bracket))],
    outcome: [ALL, "Wins", "Losses"],
    season: [ALL, ...distinct(matches.map(seasonOf))],
    map: [ALL, ...distinct(matches.map((m) => mapKey(m.map)))],
    review: [ALL, FLAGGED],
    friendlyComp: countedOptions(matches.map((m) => m.friendlyComp)),
    enemyComp: countedOptions(matches.map((m) => m.enemyComp)),
  };
}

/** ISO "YYYY-MM-DD" strings compare lexically the same as chronologically. */
function inDateRange(m: MatchSummary, f: MatchFilters): boolean {
  if (!f.dateFrom && !f.dateTo) return true;
  if (!m.date) return false; // no bound to compare against — exclude, don't guess
  return (!f.dateFrom || m.date >= f.dateFrom) && (!f.dateTo || m.date <= f.dateTo);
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
      (f.review === ALL || m.flagged) &&
      (f.friendlyComp === ALL || m.friendlyComp === f.friendlyComp) &&
      (f.enemyComp === ALL || m.enemyComp === f.enemyComp) &&
      inDateRange(m, f)
  );
}

/** "YYYY-MM-DDTHH:MM", sortable lexically the same as chronologically — the
 * match's actual in-game date/time, not when it happened to be uploaded/
 * ingested. Matches with no parseable date sort last (not guessed). */
function sortKey(m: MatchSummary): string {
  if (!m.date) return "";
  return `${m.date}T${m.time ?? "00:00"}`;
}

/** Most recent match first, by the match's own date/time — independent of
 * upload/ingestion order (store.list_ids() orders by ingested_at/mtime,
 * which can differ from play order for a batch-uploaded log or a backfill). */
export function sortByDate(matches: MatchSummary[]): MatchSummary[] {
  return [...matches].sort((a, b) => sortKey(b).localeCompare(sortKey(a)));
}
