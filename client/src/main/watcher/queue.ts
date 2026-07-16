/**
 * Filesystem offline spool for segments that failed to upload — a sleep or
 * wifi drop mid-match must not lose a completed match (see
 * docs/history/remote_client_architecture.md §4 "Offline queue"). Spooled to
 * disk (not kept in memory) under `<userData>/queue/`, drained oldest-first
 * on each watcher tick, and removed only once the upload actually succeeds.
 */

import { app } from "electron";
import fs from "node:fs";
import path from "node:path";

function queueDir(): string {
  const dir = path.join(app.getPath("userData"), "queue");
  fs.mkdirSync(dir, { recursive: true });
  return dir;
}

/** Spool a failed segment's lines to disk; returns the spool filename. */
export function spool(lines: string[]): string {
  const dir = queueDir();
  const filename = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}.txt`;
  fs.writeFileSync(path.join(dir, filename), `${lines.join("\n")}\n`, "utf-8");
  return filename;
}

/** Spooled filenames, oldest first (filenames are millis-prefixed, so a
 * lexical sort is a chronological sort). */
export function listSpooled(): string[] {
  return fs
    .readdirSync(queueDir())
    .filter((f) => f.endsWith(".txt"))
    .sort();
}

export function readSpooled(filename: string): string[] {
  return fs.readFileSync(path.join(queueDir(), filename), "utf-8").split("\n");
}

export function removeSpooled(filename: string): void {
  fs.rmSync(path.join(queueDir(), filename), { force: true });
}
