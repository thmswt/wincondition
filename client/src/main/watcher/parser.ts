/**
 * Direct TypeScript port of analyzer/parser.py's line-splitting primitives
 * (`_TS_RE`, `_parse_timestamp`, `_split_csv`) — the small, dependency-light
 * pieces `segmenter.ts` needs. Not a full port of parser.py's Event/Advanced
 * decoding; the client never runs the analysis pipeline, only segmentation
 * (see docs/history/remote_client_architecture.md §4).
 */

// M/D/YYYY HH:MM:SS.ffff␣␣<csv payload>  (two spaces before the CSV — see
// CLAUDE.md's "Combat log format notes").
const TS_RE = /^(\d+\/\d+\/\d{4})\s+(\d+:\d+:\d+\.\d+)\s{2}(.*)$/;

/** Split a combat-log CSV line, honouring double-quoted fields. Mirrors
 * parser.py's `_split_csv` state machine exactly (no comma/quote escaping
 * in WoW's format, so this simple pass is sufficient and fast). */
export function splitCsv(payload: string): string[] {
  const out: string[] = [];
  let buf = "";
  let inQuotes = false;
  for (const ch of payload) {
    if (ch === '"') {
      inQuotes = !inQuotes;
    } else if (ch === "," && !inQuotes) {
      out.push(buf);
      buf = "";
    } else {
      buf += ch;
    }
  }
  out.push(buf);
  return out;
}

/** Mirrors parser.py's `_parse_timestamp` (millisecond precision is enough
 * here — the client only needs correct ordering/segmentation, not the
 * microsecond fidelity the full analyzer pipeline preserves). */
export function parseTimestamp(dateS: string, timeS: string): Date {
  const [monthS, dayS, yearS] = dateS.split("/");
  const [secPart, fracPart = "0"] = timeS.split(".");
  const [hh, mm, ss] = secPart.split(":").map(Number);
  const micros = Number(fracPart.padEnd(6, "0").slice(0, 6));
  const ms = Math.floor(micros / 1000);
  return new Date(
    Number(yearS),
    Number(monthS) - 1,
    Number(dayS),
    hh,
    mm,
    ss,
    ms
  );
}

export interface QuickParsed {
  ts: Date | null;
  subevent: string;
  fields: string[];
}

/** Cheap parse -> {ts, subevent, fields}, or null for a non-event line.
 * Mirrors segmenter.py's `quick_parse`. */
export function quickParse(line: string): QuickParsed | null {
  const m = TS_RE.exec(line.replace(/[\r\n]+$/, ""));
  if (!m) return null;
  const [, dateS, timeS, payload] = m;
  const fields = splitCsv(payload);
  let ts: Date | null = null;
  try {
    ts = parseTimestamp(dateS, timeS);
  } catch {
    ts = null;
  }
  return { ts, subevent: fields[0], fields };
}
