/**
 * Ties segmenter.ts + uploader.ts + queue.ts together into the tail loop —
 * this module's shape mirrors backend/app/watcher.py's `Watcher` class (poll
 * newest WoWCombatLog*.txt, feed lines to the segmenter, upload completed
 * segments) but uploads over HTTP instead of ingesting in-process, per
 * docs/history/remote_client_architecture.md §4.
 *
 * Deliberately a separate small loop from watcher.py's rather than a forced
 * shared abstraction across the Python/TypeScript boundary (see the
 * architecture doc's `tailer.ts` note).
 */

import { EventEmitter } from "node:events";
import fs from "node:fs";
import path from "node:path";
import { randomUUID } from "node:crypto";

import { MatchSegmenter, plausible, type Segment } from "./segmenter";
import { ClaimDetector, type DetectedCharacter } from "./claim";
import * as uploader from "./uploader";
import * as claimsApi from "./claims-api";
import * as queue from "./queue";
import type {
  AppConfig,
  ClaimSession,
  CurrentMatch,
  UploadRecord,
  WatcherState,
  WatcherStatus,
} from "@shared/types";

// Backstop: finalize an in-progress segment after this long with no new
// combat-log lines, mirroring config.WATCHER_IDLE_FINALIZE_SECONDS's default
// (120s) so a match that ends without a detectable wipe/zone-change-out
// can't leave the tray stuck "Recording" forever.
const IDLE_FINALIZE_MS = 120_000;

const MAX_UPLOAD_HISTORY = 200;

function statSizeSafe(filePath: string): number {
  try {
    return fs.statSync(filePath).size;
  } catch {
    return 0;
  }
}

function newestLogFile(dir: string): string | null {
  if (!dir) return null;
  let entries: string[];
  try {
    entries = fs.readdirSync(dir).filter((f) => /^WoWCombatLog.*\.txt$/i.test(f));
  } catch {
    return null;
  }
  let newest: { file: string; mtime: number } | null = null;
  for (const f of entries) {
    const full = path.join(dir, f);
    try {
      const mtime = fs.statSync(full).mtimeMs;
      if (!newest || mtime > newest.mtime) newest = { file: full, mtime };
    } catch {
      // skip a file that vanished mid-scan
    }
  }
  return newest ? newest.file : null;
}

export class WatcherRuntime extends EventEmitter {
  private state: WatcherState = "offline";
  private seg = new MatchSegmenter();
  private timer: ReturnType<typeof setInterval> | null = null;
  private queueTimer: ReturnType<typeof setInterval> | null = null;

  private activeFile: string | null = null;
  private firstAttach = true;
  private offset = 0;
  private leftover = "";
  private lastLineAt = 0;

  private logFile: string | null = null;
  private errorMsg: string | null = null;
  private message: string | null = null;

  private uploads: UploadRecord[] = [];
  private recordSpoolFile = new Map<string, string>();
  private matchesSeen = 0;
  private uploadedCount = 0;
  private failedCount = 0;
  private draining = false;

  private claimSession: ClaimSession | null = null;
  private claimDetector: ClaimDetector | null = null;

  constructor(private getConfig: () => AppConfig) {
    super();
  }

  status(): WatcherStatus {
    return {
      state: this.state,
      logDir: this.getConfig().wowLogDir,
      logFile: this.logFile,
      current: this.currentMatch(),
      matchesSeen: this.matchesSeen,
      uploadedCount: this.uploadedCount,
      failedCount: this.failedCount,
      queuedCount: queue.listSpooled().length,
      error: this.errorMsg,
      message: this.message,
    };
  }

  uploadHistory(): UploadRecord[] {
    return this.uploads;
  }

  claimStatus(): ClaimSession | null {
    return this.claimSession;
  }

  /** Starts a character-claim session (backend/app/claims.py) and arms the
   * live-line detector (claim.ts). Auto-starts the tail loop if it isn't
   * already running - a claim needs fresh combat-log activity to detect
   * anything. */
  async startClaim(): Promise<ClaimSession> {
    const cfg = this.getConfig();
    if (!cfg.apiKey) {
      throw new Error("Set your API key in Settings before claiming a character.");
    }
    const session = await claimsApi.startClaim(cfg);
    this.claimSession = session;
    this.claimDetector = new ClaimDetector();
    if (this.state === "offline") this.start();
    this.emitClaim();
    return session;
  }

  /** Clears the in-progress claim (the "Cancel" button) - does not touch the
   * server-side session, which simply expires on its own. */
  cancelClaim(): void {
    this.claimSession = null;
    this.claimDetector = null;
    this.emitClaim();
  }

  /** Retry one failed, spooled upload immediately (the "Retry" button),
   * rather than waiting for the next periodic queue drain. */
  retryUpload(recordId: string): void {
    const filename = this.recordSpoolFile.get(recordId);
    if (!filename) return;
    this.updateUpload(recordId, { status: "uploading" });
    this.emitUploads();
    void (async () => {
      const cfg = this.getConfig();
      const lines = queue.readSpooled(filename);
      const outcome = await uploader.postSegment(cfg, filename, lines);
      if (outcome.ok) {
        queue.removeSpooled(filename);
        this.recordSpoolFile.delete(recordId);
        this.uploadedCount += 1;
        this.failedCount = Math.max(0, this.failedCount - 1);
        this.updateUpload(recordId, {
          status: "success",
          matchCount: outcome.matchCount ?? null,
          enrichedCount: outcome.enrichedCount ?? null,
          matchIds: outcome.matchIds ?? [],
          error: null,
        });
      } else {
        this.updateUpload(recordId, { status: "error", error: outcome.error ?? "upload failed" });
      }
      this.emitStatus();
      this.emitUploads();
      this.emitUploadResult(recordId);
      if (outcome.ok) void this.refreshPendingEnrichment();
    })();
  }

  start(): void {
    if (this.timer) return;
    const cfg = this.getConfig();
    this.errorMsg = null;
    this.message = cfg.wowLogDir && fs.existsSync(cfg.wowLogDir) ? null : "log directory not found";
    this.seg = new MatchSegmenter();
    this.activeFile = null;
    this.firstAttach = true;
    this.offset = 0;
    this.leftover = "";
    this.setState("online");

    const pollMs = Math.max(250, cfg.pollSeconds * 1000);
    this.tick();
    this.timer = setInterval(() => this.tick(), pollMs);
    this.queueTimer = setInterval(() => void this.drainQueue(), Math.max(5000, pollMs * 5));
    this.emitStatus();
  }

  /** Stops watching. Mirrors watcher.py's stop(): an in-progress match is
   * simply abandoned, not force-ingested — a half-recorded segment isn't
   * something we want auto-uploaded. */
  stop(): void {
    if (this.timer) clearInterval(this.timer);
    if (this.queueTimer) clearInterval(this.queueTimer);
    this.timer = null;
    this.queueTimer = null;
    this.setState("offline");
    this.message = null;
    this.emitStatus();
  }

  // -- internals -------------------------------------------------------

  private currentMatch(): CurrentMatch | null {
    if (!this.seg.inArena) return null;
    return { map: this.seg.map, startedAt: this.seg.startDt ? this.seg.startDt.toISOString() : null };
  }

  private setState(state: WatcherState): void {
    this.state = state;
  }

  private tick(): void {
    try {
      const cfg = this.getConfig();
      const newest = newestLogFile(cfg.wowLogDir);
      if (newest !== this.activeFile) {
        this.finalizeOpen("log file rotated");
        this.activeFile = newest;
        this.leftover = "";
        if (newest === null) {
          this.logFile = null;
          this.message = "waiting for combat log";
        } else {
          // Tail from the current end on the very first file this run
          // attaches to (live tail, don't replay history through the live
          // path — that's the batch-upload flow's job); any later rotation
          // is a fresh session, so read it from the start.
          this.offset = this.firstAttach ? statSizeSafe(newest) : 0;
          this.logFile = path.basename(newest);
          this.message = null;
        }
        this.firstAttach = false;
      }
      if (this.activeFile) this.readNew(this.activeFile);

      if (
        this.seg.inArena &&
        this.lastLineAt &&
        Date.now() - this.lastLineAt > IDLE_FINALIZE_MS
      ) {
        this.finalizeOpen("idle timeout");
      }
    } catch (err) {
      this.errorMsg = `watcher error: ${err instanceof Error ? err.message : String(err)}`;
    }
    this.checkClaimExpiry();
    this.emitStatus();
  }

  /** No server poll needed to notice a claim timed out - the client already
   * knows `expiresAt` from `startClaim()`'s response, so it just compares
   * against the clock on every tick. */
  private checkClaimExpiry(): void {
    if (this.claimSession?.status !== "pending") return;
    if (Date.now() < new Date(this.claimSession.expiresAt).getTime()) return;
    this.claimSession = { ...this.claimSession, status: "expired" };
    this.claimDetector = null;
    this.emitClaim();
  }

  private readNew(filePath: string): void {
    let data: Buffer;
    try {
      const fd = fs.openSync(filePath, "r");
      try {
        const end = fs.fstatSync(fd).size;
        if (end < this.offset) {
          // file truncated / replaced in place
          this.offset = 0;
          this.leftover = "";
        }
        const length = end - this.offset;
        if (length <= 0) return;
        const buf = Buffer.alloc(length);
        fs.readSync(fd, buf, 0, length, this.offset);
        this.offset = end;
        data = buf;
      } finally {
        fs.closeSync(fd);
      }
    } catch (err) {
      this.errorMsg = `read error: ${err instanceof Error ? err.message : String(err)}`;
      return;
    }

    const text = this.leftover + data.toString("utf-8");
    const lines = text.split("\n");
    this.leftover = lines.pop() ?? ""; // trailing partial line, if any
    for (const line of lines) {
      if (!line.trim()) continue;
      try {
        this.handleLine(line);
      } catch (err) {
        // One malformed line must never kill the watcher / freeze it in
        // "Recording" — record it and keep going.
        this.errorMsg = `line parse error: ${err instanceof Error ? err.message : String(err)}`;
      }
    }
  }

  private handleLine(line: string): void {
    const seg = this.seg.feed(line);
    this.syncStatus();
    if (seg !== null) void this.completeSegment(seg);

    if (this.claimDetector && this.claimSession?.status === "pending") {
      const detected = this.claimDetector.feed(line);
      if (detected) void this.confirmClaim(detected);
    }
  }

  private async confirmClaim(detected: DetectedCharacter): Promise<void> {
    const session = this.claimSession;
    if (!session) return;
    // Stop feeding further lines the moment we've found a candidate - a
    // second MINE-flagged unit later in the same session (there shouldn't
    // be one) must never overwrite an in-flight confirmation.
    this.claimDetector = null;
    try {
      const cfg = this.getConfig();
      this.claimSession = await claimsApi.confirmClaim(
        cfg, session.claimId, detected.guid, detected.name
      );
    } catch (err) {
      this.claimSession = {
        ...session,
        status: "error",
        error: err instanceof Error ? err.message : String(err),
      };
    }
    this.emitClaim();
  }

  private finalizeOpen(reason: string): void {
    const seg = this.seg.flush(reason);
    this.syncStatus();
    if (seg !== null) void this.completeSegment(seg);
  }

  private syncStatus(): void {
    if (this.seg.inArena) {
      this.lastLineAt = Date.now();
      if (this.state !== "recording") this.setState("recording");
      this.message = null;
    } else if (this.state === "recording") {
      this.setState("online");
    }
  }

  private async completeSegment(seg: Segment): Promise<void> {
    if (!plausible(seg)) {
      this.message = `discarded short segment (${seg.reason})`;
      return;
    }

    this.matchesSeen += 1;
    const id = randomUUID();
    const record: UploadRecord = {
      id,
      startedAt: seg.startDt ? seg.startDt.toISOString() : new Date().toISOString(),
      map: seg.map,
      reason: seg.reason,
      lineCount: seg.lines.length,
      status: "uploading",
      error: null,
      matchCount: null,
      enrichedCount: null,
      matchIds: [],
    };
    this.pushUpload(record);
    this.emitUploads();

    const cfg = this.getConfig();
    const filename = `segment-${id}.txt`;
    const outcome = await uploader.postSegment(cfg, filename, seg.lines);
    if (outcome.ok) {
      this.uploadedCount += 1;
      this.updateUpload(id, {
        status: "success",
        matchCount: outcome.matchCount ?? null,
        enrichedCount: outcome.enrichedCount ?? null,
        matchIds: outcome.matchIds ?? [],
        error: null,
      });
    } else {
      this.failedCount += 1;
      const spoolFile = queue.spool(seg.lines);
      this.recordSpoolFile.set(id, spoolFile);
      this.updateUpload(id, { status: "error", error: outcome.error ?? "upload failed" });
    }
    this.emitStatus();
    this.emitUploads();
    this.emitUploadResult(id);
    if (outcome.ok) void this.refreshPendingEnrichment();
  }

  private async drainQueue(): Promise<void> {
    if (this.draining) return;
    const cfg = this.getConfig();
    if (!cfg.apiKey) return;
    this.draining = true;
    let didUpload = false;
    try {
      for (const filename of queue.listSpooled()) {
        const lines = queue.readSpooled(filename);
        const outcome = await uploader.postSegment(cfg, filename, lines);
        const recordId = this.findRecordBySpoolFile(filename);
        if (outcome.ok) {
          queue.removeSpooled(filename);
          if (recordId) this.recordSpoolFile.delete(recordId);
          this.uploadedCount += 1;
          this.failedCount = Math.max(0, this.failedCount - 1);
          if (recordId) {
            this.updateUpload(recordId, {
              status: "success",
              matchCount: outcome.matchCount ?? null,
              enrichedCount: outcome.enrichedCount ?? null,
              matchIds: outcome.matchIds ?? [],
              error: null,
            });
            this.emitUploadResult(recordId);
          }
          didUpload = true;
        } else {
          if (recordId) {
            this.updateUpload(recordId, { error: outcome.error ?? "upload failed" });
          }
          // Stop the sweep on the first still-failing item — most likely
          // still offline, so hammering the rest of the queue is wasted.
          break;
        }
      }
    } finally {
      this.draining = false;
      this.emitStatus();
      this.emitUploads();
      if (didUpload) void this.refreshPendingEnrichment();
    }
  }

  /** Rechecks upload-history rows still showing "combat log only" against
   * the server's current truth, piggybacking on a match upload that just
   * succeeded (never a standalone timer - ArenaAnalytics enrichment only
   * ever changes when the addon flushes on /reload or exit, so there's
   * nothing to gain from polling on a clock). Rather than the client
   * re-deriving correlation itself (duplicating analyzer/arena_analytics.py
   * in TypeScript), it just asks GET /matches via uploader.checkEnrichment -
   * see that function's docstring for why this is safe/cheap. */
  private async refreshPendingEnrichment(): Promise<void> {
    const pending = this.uploads.filter(
      (u) => u.matchIds.length > 0 && (u.enrichedCount ?? 0) < (u.matchCount ?? 0)
    );
    if (pending.length === 0) return;

    const enriched = await uploader.checkEnrichment(this.getConfig());
    if (enriched.size === 0) return;

    let changed = false;
    for (const record of pending) {
      const newCount = record.matchIds.filter((id) => enriched.has(id)).length;
      if (newCount > (record.enrichedCount ?? 0)) {
        this.updateUpload(record.id, { enrichedCount: newCount });
        changed = true;
      }
    }
    if (changed) this.emitUploads();
  }

  private findRecordBySpoolFile(filename: string): string | null {
    for (const [recordId, f] of this.recordSpoolFile) {
      if (f === filename) return recordId;
    }
    return null;
  }

  private pushUpload(record: UploadRecord): void {
    this.uploads.unshift(record);
    if (this.uploads.length > MAX_UPLOAD_HISTORY) this.uploads.length = MAX_UPLOAD_HISTORY;
  }

  private updateUpload(id: string, patch: Partial<UploadRecord>): void {
    const idx = this.uploads.findIndex((u) => u.id === id);
    if (idx === -1) return;
    this.uploads[idx] = { ...this.uploads[idx], ...patch };
  }

  private emitStatus(): void {
    this.emit("status", this.status());
  }

  private emitUploads(): void {
    this.emit("uploads", this.uploads);
  }

  /** Fires once per settled upload attempt (success or error) — separate
   * from the full-list "uploads" event so index.ts can show exactly one
   * tray notification per attempt without diffing the list itself. */
  private emitUploadResult(recordId: string): void {
    const record = this.uploads.find((u) => u.id === recordId);
    if (record) this.emit("upload-result", record);
  }

  private emitClaim(): void {
    this.emit("claim", this.claimSession);
  }
}
