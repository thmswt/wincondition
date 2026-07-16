/**
 * Feeds logs/WoWCombatLog.txt through both the Python segmenter
 * (backend/app/segmenter.py, via dump_segments.py) and the TypeScript port
 * (src/main/watcher/segmenter.ts), and diffs the resulting segment
 * boundaries/reasons — catches drift between the two implementations
 * without porting the whole test suite (see
 * docs/history/remote_client_architecture.md §4).
 *
 *     npm run parity-check
 */

import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { segmentLines } from "../src/main/watcher/segmenter";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..");
const LOG_PATH = path.join(REPO_ROOT, "logs", "WoWCombatLog.txt");

interface PySegment {
  lineCount: number;
  map: string;
  startDt: string | null;
  hadDeath: boolean;
  reason: string;
  plausible: boolean;
}

function runPython(): PySegment[] {
  const script = path.join(__dirname, "dump_segments.py");
  const python = process.platform === "win32" ? "python" : "python3";
  const result = spawnSync(python, [script, LOG_PATH], {
    encoding: "utf-8",
    maxBuffer: 1024 * 1024 * 64,
  });
  if (result.status !== 0) {
    throw new Error(`dump_segments.py failed: ${result.stderr}`);
  }
  return JSON.parse(result.stdout) as PySegment[];
}

// segmenter.ts's parseTimestamp builds a Date from the log's local
// wall-clock components via the local-time constructor overload, so reading
// it back out through the local getters (not toISOString(), which converts
// to UTC) round-trips exactly — matching Python's naive (no-tz) isoformat().
function localIso(d: Date): string {
  const pad = (n: number, len = 2) => String(n).padStart(len, "0");
  return (
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` +
    `T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`
  );
}

function runTs(): PySegment[] {
  const text = readFileSync(LOG_PATH, "utf-8");
  const lines = text.split("\n");
  return segmentLines(lines).map((seg) => ({
    lineCount: seg.lines.length,
    map: seg.map,
    startDt: seg.startDt ? localIso(seg.startDt) : null,
    hadDeath: seg.hadDeath,
    reason: seg.reason,
    plausible: seg.lines.length >= 50 && seg.hadDeath,
  }));
}

function main(): void {
  console.log(`Parity check against ${LOG_PATH}`);
  const py = runPython();
  const ts = runTs();

  let ok = true;
  if (py.length !== ts.length) {
    ok = false;
    console.error(`✗ segment count differs: python=${py.length} ts=${ts.length}`);
  }

  const n = Math.max(py.length, ts.length);
  for (let i = 0; i < n; i += 1) {
    const p = py[i];
    const t = ts[i];
    if (!p || !t) {
      ok = false;
      console.error(`✗ segment[${i}]: python=${JSON.stringify(p)} ts=${JSON.stringify(t)}`);
      continue;
    }
    // startDt is compared to the second (not millisecond) — parseTimestamp's
    // microsecond->millisecond rounding can legitimately differ from
    // Python's microsecond value in the last digit.
    const mismatches: string[] = [];
    if (p.lineCount !== t.lineCount) mismatches.push(`lineCount ${p.lineCount} != ${t.lineCount}`);
    if (p.map !== t.map) mismatches.push(`map ${p.map} != ${t.map}`);
    if (p.hadDeath !== t.hadDeath) mismatches.push(`hadDeath ${p.hadDeath} != ${t.hadDeath}`);
    if (p.reason !== t.reason) mismatches.push(`reason ${p.reason} != ${t.reason}`);
    if (p.plausible !== t.plausible) mismatches.push(`plausible ${p.plausible} != ${t.plausible}`);
    const pSec = p.startDt?.slice(0, 19);
    const tSec = t.startDt?.slice(0, 19);
    if (pSec !== tSec) mismatches.push(`startDt ${p.startDt} != ${t.startDt}`);

    if (mismatches.length > 0) {
      ok = false;
      console.error(`✗ segment[${i}]: ${mismatches.join("; ")}`);
    } else {
      console.log(`✓ segment[${i}]: ${t.map} (${t.lineCount} lines, ${t.reason})`);
    }
  }

  if (!ok) {
    console.error("\nParity check FAILED — segmenter.ts has drifted from segmenter.py.");
    process.exit(1);
  }
  console.log(`\nParity check passed — ${n} segment(s) match.`);
}

main();
