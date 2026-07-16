/**
 * Direct TypeScript port of backend/app/segmenter.py's `MatchSegmenter` —
 * the reference implementation this is parity-checked against (see
 * scripts/parity-check.ts and docs/history/remote_client_architecture.md
 * §4). Keep this in lockstep with segmenter.py: any boundary-detection
 * change there must be mirrored here.
 *
 * Pure state machine, no I/O. `feed(line)` returns a completed segment when
 * a match just ended on that line; `flush()` closes an open match.
 */

import { quickParse } from "./parser";

// TBC/WotLK arena instance map ids (ZONE_CHANGE arg 1).
const ARENA_MAP_IDS = new Set([559, 562, 572, 617, 618]);

// Object flags we need (mirror analyzer/parser.py).
const FLAG_PLAYER = 0x400;
const FLAG_FRIENDLY = 0x10;
const FLAG_HOSTILE = 0x40;

// A segment must clear this bar before it's worth uploading, so stray zone
// changes / aborted matches don't produce junk uploads.
export const MIN_SEGMENT_LINES = 50;

export interface Segment {
  lines: string[];
  map: string;
  startDt: Date | null;
  hadDeath: boolean;
  reason: string;
}

function flagsOf(token: string | undefined): number {
  if (!token || !token.startsWith("0x")) return 0;
  const n = parseInt(token, 16);
  return Number.isNaN(n) ? 0 : n;
}

function safeInt(token: string | undefined): number | null {
  if (token === undefined) return null;
  const n = parseInt(token, 10);
  return Number.isNaN(n) ? null : n;
}

export class MatchSegmenter {
  inArena = false;
  map = "Unknown";
  startDt: Date | null = null;

  private buffer: string[] = [];
  private teams = new Map<string, "friendly" | "enemy">();
  private dead = new Set<string>();

  /** Process one line. Returns a completed segment if a match just ended on
   * this line (including the previous one when a new arena begins). */
  feed(line: string): Segment | null {
    const parsed = quickParse(line);
    if (parsed === null) {
      if (this.inArena) this.buffer.push(line);
      return null;
    }
    const { ts, subevent, fields } = parsed;

    if (!this.inArena) {
      if (this.isArenaStart(subevent, fields)) {
        this.begin(ts, subevent, fields, line);
      }
      return null;
    }

    // Already recording.
    if (subevent === "ZONE_CHANGE") {
      const mapid = fields.length > 1 ? safeInt(fields[1]) : null;
      if (mapid !== null && ARENA_MAP_IDS.has(mapid)) {
        // map only just became known (prep-started segment), don't restart
        if (this.map === "Unknown" && this.buffer.length < MIN_SEGMENT_LINES) {
          this.map = fields.length > 2 ? fields[2] : this.map;
          this.buffer.push(line);
          return null;
        }
        const seg = this.close("new arena started");
        this.begin(ts, subevent, fields, line);
        return seg;
      }
      // zoned out of the arena
      this.buffer.push(line);
      return this.close("left arena");
    }

    this.buffer.push(line);
    this.track(subevent, fields);
    if (this.teamWiped()) {
      return this.close("team wiped");
    }
    return null;
  }

  /** Close an open match (end of file / idle). Null if not recording. */
  flush(reason = "end of log"): Segment | null {
    return this.inArena ? this.close(reason) : null;
  }

  // -- internals -----------------------------------------------------------

  private isArenaStart(subevent: string, fields: string[]): boolean {
    if (subevent === "ZONE_CHANGE" && fields.length > 1) {
      return ARENA_MAP_IDS.has(safeInt(fields[1]) ?? -1);
    }
    if (
      (subevent === "SPELL_AURA_APPLIED" || subevent === "SPELL_AURA_REFRESH") &&
      fields.length > 10
    ) {
      return fields[10] === "Arena Preparation";
    }
    return false;
  }

  private begin(ts: Date | null, subevent: string, fields: string[], line: string): void {
    this.inArena = true;
    this.buffer = [line];
    this.teams = new Map();
    this.dead = new Set();
    this.startDt = ts;
    this.map = subevent === "ZONE_CHANGE" && fields.length > 2 ? fields[2] : "Unknown";
    this.track(subevent, fields);
  }

  private close(reason: string): Segment {
    const seg: Segment = {
      lines: this.buffer,
      map: this.map,
      startDt: this.startDt,
      hadDeath: this.dead.size > 0,
      reason,
    };
    this.inArena = false;
    this.buffer = [];
    this.teams = new Map();
    this.dead = new Set();
    this.map = "Unknown";
    this.startDt = null;
    return seg;
  }

  private track(subevent: string, fields: string[]): void {
    if (fields.length < 8) return;
    this.noteTeam(fields[1], fields[3]);
    this.noteTeam(fields[5], fields[7]);
    if (subevent === "UNIT_DIED" && fields[5]?.startsWith("Player-")) {
      this.dead.add(fields[5]);
    }
  }

  private noteTeam(guid: string | undefined, flagToken: string | undefined): void {
    if (!guid || !guid.startsWith("Player-") || this.teams.has(guid)) return;
    const flags = flagsOf(flagToken);
    if (!(flags & FLAG_PLAYER)) return;
    if (flags & FLAG_FRIENDLY) {
      this.teams.set(guid, "friendly");
    } else if (flags & FLAG_HOSTILE) {
      this.teams.set(guid, "enemy");
    }
  }

  private teamWiped(): boolean {
    const friendly: string[] = [];
    const enemy: string[] = [];
    for (const [guid, side] of this.teams) {
      (side === "friendly" ? friendly : enemy).push(guid);
    }
    if (friendly.length === 0 || enemy.length === 0) return false;
    const friendlyDead = friendly.every((g) => this.dead.has(g));
    const enemyDead = enemy.every((g) => this.dead.has(g));
    return friendlyDead || enemyDead;
  }
}

/** A segment worth uploading: long enough and someone died. Mirrors
 * segmenter.py's `plausible()`. */
export function plausible(seg: Segment): boolean {
  return seg.lines.length >= MIN_SEGMENT_LINES && seg.hadDeath;
}

/** Split a whole combat log's lines into match segments (all of them,
 * unfiltered — callers filter with `plausible()`). Mirrors segmenter.py's
 * `segment_file()`, but takes already-split lines (used by the batch
 * upload/backfill path and the parity check, both of which already have the
 * file in memory). */
export function segmentLines(lines: string[]): Segment[] {
  const seg = new MatchSegmenter();
  const out: Segment[] = [];
  for (const raw of lines) {
    const line = raw.replace(/\n$/, "");
    if (!line.trim()) continue;
    let done: Segment | null;
    try {
      done = seg.feed(line);
    } catch {
      continue; // never let one malformed line abort segmentation
    }
    if (done !== null) out.push(done);
  }
  const last = seg.flush();
  if (last !== null) out.push(last);
  return out;
}
