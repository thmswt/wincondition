/**
 * POST a segment to the hosted backend's `POST /matches` (the same endpoint
 * the browser upload button uses — see remote_client_architecture.md §3,
 * "reuse POST /matches, no new endpoint"), then poll
 * `GET /matches/jobs/{jobId}` until ingestion finishes.
 *
 * Retries the initial submit with backoff a few times before giving up;
 * the caller (watcher/runtime.ts) is responsible for spooling to the
 * offline queue on final failure.
 */

import fs from "node:fs";
import path from "node:path";
import * as claimsApi from "./claims-api";
import type { AppConfig, MatchSummary } from "@shared/types";

export interface UploadOutcome {
  ok: boolean;
  matchCount?: number;
  skippedCount?: number;
  enrichedCount?: number;
  matchIds?: string[];
  error?: string;
}

const MAX_ATTEMPTS = 3;
const BACKOFF_BASE_MS = 1500;
// A big historical-log backfill can take a while to ingest server-side;
// a single segment (the live-watch path) finishes in seconds, but we use
// the same generous ceiling for both since this function doesn't know which.
const POLL_TIMEOUT_MS = 5 * 60_000;
const POLL_INTERVAL_MS = 1000;

function joinUrl(base: string, suffix: string): string {
  return base.replace(/\/+$/, "") + suffix;
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// `cfg.arenaAnalyticsPath` is either an old-style full literal path (kept
// for anyone who configured it before this existed - back-compat, zero
// migration) or a new-style base path up through "...\WTF\Account\<ACCOUNT>",
// in which case the rest (\<Realm>\<Character>\SavedVariables\
// ArenaAnalytics.lua) is derived from whichever claimed character is
// currently active. Best-effort like the rest of this flow: no active
// character, an unresolved realm, or any lookup failure just means "can't
// derive a path right now" (null), same end result as a bad/missing path -
// never a failed upload over this.
async function resolveArenaAnalyticsPath(cfg: AppConfig): Promise<string | null> {
  if (!cfg.arenaAnalyticsPath) return null;
  if (/ArenaAnalytics\.lua$/i.test(cfg.arenaAnalyticsPath)) {
    return cfg.arenaAnalyticsPath;
  }
  try {
    const characters = await claimsApi.listCharacters(cfg);
    const active = characters.find((c) => c.isActive);
    if (!active?.realm) return null;
    // WoW's on-disk realm folders drop spaces from the display name (e.g.
    // "Emerald Dream" -> "EmeraldDream") - unverified for accented/
    // punctuated realm names, but a wrong guess just degrades to "no
    // enrichment," never breaks the upload.
    const realmFolder = active.realm.replace(/\s+/g, "");
    return path.join(cfg.arenaAnalyticsPath, realmFolder, active.name, "SavedVariables", "ArenaAnalytics.lua");
  } catch {
    return null;
  }
}

// Resolved + read fresh on every submit (not cached/snapshotted at segment-
// completion time) — the addon's SavedVariables file only ever grows, so a
// later read has strictly more entries to correlate against than an earlier
// one, and this also means a retried/spooled upload picks up whatever's on
// disk (and whichever character is active) at retry time rather than a
// stale snapshot. Best-effort: a missing/unreadable file (not configured,
// addon never ran, bad path, no active character) just means no enrichment
// for this upload, never a failed upload.
async function readArenaAnalyticsSnapshot(cfg: AppConfig): Promise<Buffer | null> {
  const resolved = await resolveArenaAnalyticsPath(cfg);
  if (!resolved) return null;
  try {
    return fs.readFileSync(resolved);
  } catch {
    return null;
  }
}

async function submit(cfg: AppConfig, filename: string, lines: string[]): Promise<string> {
  const form = new FormData();
  const blob = new Blob([`${lines.join("\n")}\n`], { type: "text/plain" });
  form.append("file", blob, filename);

  const arenaAnalytics = await readArenaAnalyticsSnapshot(cfg);
  if (arenaAnalytics) {
    form.append(
      "arena_analytics",
      new Blob([new Uint8Array(arenaAnalytics)]),
      "ArenaAnalytics.lua"
    );
  }

  const res = await fetch(joinUrl(cfg.backendUrl, "/matches"), {
    method: "POST",
    headers: { Authorization: `Bearer ${cfg.apiKey}` },
    body: form,
  });
  if (!res.ok) {
    throw new Error(`upload rejected: HTTP ${res.status}`);
  }
  const data = (await res.json()) as { jobId: string };
  return data.jobId;
}

interface JobStatusResponse {
  status: "pending" | "running" | "done" | "failed";
  error: string | null;
  matchCount: number;
  skippedCount: number;
  enrichedCount: number;
  matchIds: string[];
}

async function pollJob(cfg: AppConfig, jobId: string): Promise<UploadOutcome> {
  const deadline = Date.now() + POLL_TIMEOUT_MS;
  while (Date.now() < deadline) {
    const res = await fetch(joinUrl(cfg.backendUrl, `/matches/jobs/${jobId}`), {
      headers: { Authorization: `Bearer ${cfg.apiKey}` },
    });
    if (res.status === 404) {
      // Known rough edge (remote_client_architecture.md §3): the job table
      // is in-memory server-side, so a backend restart mid-poll orphans
      // this. Don't retry forever — surface it and let the user check the
      // web app's match history for whether it landed anyway.
      return {
        ok: false,
        error: "upload status unknown (server restarted?) — check your match history on the web app",
      };
    }
    if (!res.ok) {
      throw new Error(`job status check failed: HTTP ${res.status}`);
    }
    const job = (await res.json()) as JobStatusResponse;
    if (job.status === "done") {
      return {
        ok: true,
        matchCount: job.matchCount,
        skippedCount: job.skippedCount,
        enrichedCount: job.enrichedCount,
        matchIds: job.matchIds,
      };
    }
    if (job.status === "failed") {
      return { ok: false, error: job.error ?? "ingestion failed" };
    }
    await sleep(POLL_INTERVAL_MS);
  }
  return { ok: false, error: "timed out waiting for ingestion" };
}

/** Every one of this user's matches, not just this app session's uploads —
 * Watcher.tsx's "All matches" view. Throws on failure (unlike
 * checkEnrichment below, which is a silent best-effort background check);
 * this is a user-initiated fetch, so the caller shows the error directly. */
export async function listMatches(cfg: AppConfig): Promise<MatchSummary[]> {
  const res = await fetch(joinUrl(cfg.backendUrl, "/matches"), {
    headers: { Authorization: `Bearer ${cfg.apiKey}` },
  });
  if (!res.ok) {
    throw new Error(`couldn't load matches: HTTP ${res.status}`);
  }
  return (await res.json()) as MatchSummary[];
}

/** Which of this user's most-recently-played matches now have ArenaAnalytics
 * enrichment (metadata.matchType set) — used by runtime.ts to recheck
 * previously "combat log only" rows on a later upload, instead of the
 * client re-implementing analyzer/arena_analytics.py's correlation itself.
 * `limit=50` is deliberately small: pending ids are always from very recent
 * play, and GET /matches sorts newest-played-first, so they're always near
 * the top - missing one here just means it's picked up on the next upload's
 * recheck instead. Best-effort: never throws, an empty Set on any failure
 * (network, non-200) so this can never disrupt the upload flow that
 * triggers it. */
export async function checkEnrichment(cfg: AppConfig): Promise<Set<string>> {
  try {
    const res = await fetch(joinUrl(cfg.backendUrl, "/matches?limit=50"), {
      headers: { Authorization: `Bearer ${cfg.apiKey}` },
    });
    if (!res.ok) return new Set();
    const summaries = (await res.json()) as MatchSummary[];
    return new Set(summaries.filter((s) => s.matchType != null).map((s) => s.id));
  } catch {
    return new Set();
  }
}

/** Upload one segment (or one spooled retry) end to end: submit, then poll
 * until ingestion finishes. Retries the submit step with backoff; a failure
 * that survives all attempts is returned as `{ ok: false }`, never thrown. */
export async function postSegment(
  cfg: AppConfig,
  filename: string,
  lines: string[]
): Promise<UploadOutcome> {
  let lastError = "upload failed";
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt += 1) {
    try {
      const jobId = await submit(cfg, filename, lines);
      return await pollJob(cfg, jobId);
    } catch (err) {
      lastError = err instanceof Error ? err.message : String(err);
      if (attempt < MAX_ATTEMPTS) {
        await sleep(BACKOFF_BASE_MS * attempt);
      }
    }
  }
  return { ok: false, error: lastError };
}
