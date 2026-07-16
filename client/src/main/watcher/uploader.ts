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
import type { AppConfig } from "@shared/types";

export interface UploadOutcome {
  ok: boolean;
  matchCount?: number;
  skippedCount?: number;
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

// Read fresh on every submit (not cached/snapshotted at segment-completion
// time) — the addon's SavedVariables file only ever grows, so a later read
// has strictly more entries to correlate against than an earlier one, and
// this also means a retried/spooled upload picks up whatever's on disk at
// retry time rather than a stale snapshot. Best-effort: a missing/unreadable
// file (not configured, addon never ran, bad path) just means no enrichment
// for this upload, never a failed upload.
function readArenaAnalyticsSnapshot(cfg: AppConfig): Buffer | null {
  if (!cfg.arenaAnalyticsPath) return null;
  try {
    return fs.readFileSync(cfg.arenaAnalyticsPath);
  } catch {
    return null;
  }
}

async function submit(cfg: AppConfig, filename: string, lines: string[]): Promise<string> {
  const form = new FormData();
  const blob = new Blob([`${lines.join("\n")}\n`], { type: "text/plain" });
  form.append("file", blob, filename);

  const arenaAnalytics = readArenaAnalyticsSnapshot(cfg);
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
      return { ok: true, matchCount: job.matchCount, skippedCount: job.skippedCount };
    }
    if (job.status === "failed") {
      return { ok: false, error: job.error ?? "ingestion failed" };
    }
    await sleep(POLL_INTERVAL_MS);
  }
  return { ok: false, error: "timed out waiting for ingestion" };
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
