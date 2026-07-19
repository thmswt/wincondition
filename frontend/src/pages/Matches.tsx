import { type MouseEvent, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  useDeleteMatch,
  useGuides,
  useHealth,
  useJob,
  useMatches,
  useStartWatcher,
  useStopWatcher,
  useUpdateAnnotation,
  useUploadMatch,
  useWatcherStatus,
} from "../api/hooks";
import type { MatchSummary, Player, WatcherStatus } from "../api/types";
import { ClassGlyph, ErrorNote, PageHeader, Spinner } from "../components/ui";
import { findMatchGuide } from "../lib/guides";
import { classesFromComp, clock, matchDate, outcomeBadge } from "../lib/wow";
import {
  ALL,
  applyFilters,
  defaultMatchFilters,
  deriveOptions,
  sortByDate,
  type CompOption,
  type MatchFilters,
} from "../lib/filters";

function teamPlayers(m: MatchSummary, team: Player["team"]) {
  return m.players.filter((p) => p.team === team);
}

function FilterRow({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: string[];
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <div className="flex items-center gap-2">
      <span className="font-display text-[10px] tracking-[1px] text-arena-faint">
        {label}
      </span>
      <div className="flex gap-[5px]">
        {options.map((o) => {
          const active = value === o;
          return (
            <button
              key={o}
              onClick={() => onChange(o)}
              className="rounded-[7px] border px-[11px] py-[5px] text-[12px] font-semibold"
              style={{
                background: active ? "rgb(var(--arena-gold) / 0.12)" : "rgb(var(--arena-raised))",
                borderColor: active ? "rgb(var(--arena-gold) / 0.35)" : "rgb(var(--arena-border))",
                color: active ? "rgb(var(--arena-gold))" : "rgb(var(--arena-muted))",
              }}
            >
              {o}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** Comp-code dropdown that renders each option as its class glyphs (not the
 * bare letter code) — a popover built from scratch (same open/close +
 * click-outside pattern as DateRangePicker below) since a native <select>
 * can't render icons inside its options. */
function CompFilterDropdown({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: CompOption[];
  value: string;
  onChange: (v: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const active = value !== ALL;
  const pick = (v: string) => {
    onChange(v);
    setOpen(false);
  };

  return (
    <div className="relative flex items-center gap-2">
      <span className="font-display text-[10px] tracking-[1px] text-arena-faint">
        {label}
      </span>
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-[6px] rounded-[7px] border px-[9px] py-[5px] text-[12px] font-semibold"
        style={{
          background: active ? "rgb(var(--arena-gold) / 0.12)" : "rgb(var(--arena-raised))",
          borderColor: active ? "rgb(var(--arena-gold) / 0.35)" : "rgb(var(--arena-border))",
          color: active ? "rgb(var(--arena-gold))" : "rgb(var(--arena-muted))",
        }}
      >
        {active ? (
          <span className="flex gap-[2px]">
            {classesFromComp(value).map((cls, i) => (
              <ClassGlyph key={i} cls={cls} size={14} />
            ))}
          </span>
        ) : (
          "All"
        )}
      </button>

      {open && (
        <>
          <div className="fixed inset-0 z-10" onClick={() => setOpen(false)} />
          <div
            className="absolute left-0 top-[calc(100%+6px)] z-20 max-h-[300px] w-[170px] overflow-y-auto rounded-xl border p-1 shadow-xl"
            style={{ background: "rgb(var(--arena-panel))", borderColor: "rgb(var(--arena-gold) / 0.2)" }}
          >
            <button
              onClick={() => pick(ALL)}
              className="flex w-full items-center rounded-lg px-2 py-[6px] text-left text-[12px] hover:bg-arena-raised"
              style={{ color: value === ALL ? "rgb(var(--arena-gold))" : "rgb(var(--arena-dim))" }}
            >
              All
            </button>
            {options.map((o) => (
              <button
                key={o.value}
                onClick={() => pick(o.value)}
                className="flex w-full items-center gap-[6px] rounded-lg px-2 py-[6px] text-left text-[12px] hover:bg-arena-raised"
                style={{ color: value === o.value ? "rgb(var(--arena-gold))" : "rgb(var(--arena-dim))" }}
              >
                <span className="flex flex-shrink-0 gap-[2px]">
                  {classesFromComp(o.value).map((cls, i) => (
                    <ClassGlyph key={i} cls={cls} size={14} />
                  ))}
                </span>
                <span className="flex-1 truncate">{o.value}</span>
                <span className="text-arena-faint">{o.count}</span>
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

const MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const MONTH_SHORT = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];
const DAY_LABELS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

function parseISODate(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}

function isoOfDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function shortLabel(iso: string): string {
  const [, m, d] = iso.split("-").map(Number);
  return `${MONTH_SHORT[m - 1]} ${d}`;
}

/** One month's day cells for the calendar grid — nulls pad out the leading
 * blanks before the 1st so every week is a full 7-cell row. */
function monthCells(viewMonth: Date): (Date | null)[] {
  const year = viewMonth.getFullYear();
  const month = viewMonth.getMonth();
  const startOffset = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const cells: (Date | null)[] = new Array(startOffset).fill(null);
  for (let d = 1; d <= daysInMonth; d++) cells.push(new Date(year, month, d));
  return cells;
}

/** Calendar-dropdown date-range picker (self-built — no native `<input
 * type=date>`, which can't be themed for a dark UI). Two-click range
 * selection: first click sets a provisional single-day range so there's
 * immediate feedback, second click closes the range (and the popover). */
function DateRangePicker({
  from,
  to,
  onChange,
}: {
  from: string;
  to: string;
  onChange: (from: string, to: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [viewMonth, setViewMonth] = useState(() =>
    parseISODate(to || isoOfDate(new Date()))
  );
  const [anchor, setAnchor] = useState<string | null>(null);

  const label =
    !from && !to
      ? "All time"
      : from === to
      ? shortLabel(from)
      : `${shortLabel(from)} – ${shortLabel(to)}`;

  const shiftMonth = (delta: number) =>
    setViewMonth((v) => new Date(v.getFullYear(), v.getMonth() + delta, 1));

  const pickDay = (iso: string) => {
    if (anchor == null) {
      setAnchor(iso);
      onChange(iso, iso);
    } else {
      const [start, end] = iso < anchor ? [iso, anchor] : [anchor, iso];
      onChange(start, end);
      setAnchor(null);
      setOpen(false);
    }
  };

  return (
    <div className="relative flex items-center gap-2">
      <span className="font-display text-[10px] tracking-[1px] text-arena-faint">
        DATE
      </span>
      <button
        onClick={() => setOpen((v) => !v)}
        className="rounded-[7px] border px-[11px] py-[5px] text-[12px] font-semibold"
        style={{
          background: "rgb(var(--arena-raised))",
          borderColor: "rgb(var(--arena-border))",
          color: "rgb(var(--arena-gold))",
        }}
      >
        {label}
      </button>
      {(from || to) && (
        <button
          onClick={() => {
            onChange("", "");
            setAnchor(null);
          }}
          className="text-[11px] text-arena-faint hover:text-arena-dim"
        >
          Clear
        </button>
      )}

      {open && (
        <>
          <div className="fixed inset-0 z-10" onClick={() => setOpen(false)} />
          <div
            className="absolute left-0 top-[calc(100%+6px)] z-20 w-[260px] rounded-xl border p-3 shadow-xl"
            style={{ background: "rgb(var(--arena-panel))", borderColor: "rgb(var(--arena-gold) / 0.2)" }}
          >
            <div className="mb-2 flex items-center justify-between">
              <button
                onClick={() => shiftMonth(-1)}
                className="flex h-6 w-6 items-center justify-center rounded text-arena-faint hover:bg-arena-raised hover:text-arena-dim"
              >
                ‹
              </button>
              <span className="font-display text-[12px] font-bold text-arena-text">
                {MONTH_NAMES[viewMonth.getMonth()]} {viewMonth.getFullYear()}
              </span>
              <button
                onClick={() => shiftMonth(1)}
                className="flex h-6 w-6 items-center justify-center rounded text-arena-faint hover:bg-arena-raised hover:text-arena-dim"
              >
                ›
              </button>
            </div>
            <div className="grid grid-cols-7 gap-y-1 text-center">
              {DAY_LABELS.map((d) => (
                <span
                  key={d}
                  className="font-display text-[9px] tracking-[0.5px] text-arena-faint"
                >
                  {d}
                </span>
              ))}
              {monthCells(viewMonth).map((d, i) => {
                if (!d) return <span key={i} />;
                const iso = isoOfDate(d);
                const inRange = !!from && !!to && iso >= from && iso <= to;
                const isEnd = iso === from || iso === to;
                return (
                  <button
                    key={i}
                    onClick={() => pickDay(iso)}
                    className="flex h-[26px] items-center justify-center rounded-full text-[12px]"
                    style={{
                      background: isEnd
                        ? "rgb(var(--arena-gold))"
                        : inRange
                        ? "rgb(var(--arena-gold) / 0.18)"
                        : "transparent",
                      color: isEnd ? "#000000" : "rgb(var(--arena-dim))",
                      fontWeight: isEnd ? 700 : 400,
                    }}
                  >
                    {d.getDate()}
                  </button>
                );
              })}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

const WATCHER_UI: Record<
  WatcherStatus["state"],
  { label: string; dot: string; pulse: boolean }
> = {
  offline: { label: "Watcher off", dot: "rgb(var(--arena-faint))", pulse: false },
  online: { label: "Watching", dot: "rgb(var(--arena-good))", pulse: false },
  recording: { label: "Recording", dot: "rgb(var(--arena-bad))", pulse: true },
};

function WatcherControl() {
  const { data: health } = useHealth();
  // Undefined while /health is still loading - defaults the poll off rather
  // than firing a request that might 404 (WINCONDITION_STORAGE=postgres
  // doesn't mount /watcher/* at all, see backend/app/main.py's gating).
  const watcherEnabled = health?.watcherEnabled ?? false;
  const { data: status } = useWatcherStatus(watcherEnabled);
  const start = useStartWatcher();
  const stop = useStopWatcher();

  // Hosted/multi-tenant deployment has no watcher to control at all - hide
  // the button entirely rather than show one that always errors.
  if (health && !watcherEnabled) return null;

  const state = status?.state ?? "offline";
  const ui = WATCHER_UI[state];
  const busy = start.isPending || stop.isPending;
  const running = state !== "offline";

  const detail =
    state === "recording" && status?.currentMatch
      ? status.currentMatch.map
      : state === "online"
      ? status?.logFile ?? "no log file"
      : status?.error ?? status?.message ?? null;

  return (
    <div className="flex items-center gap-2">
      <div
        className="flex items-center gap-2 rounded-lg border px-[11px] py-[7px]"
        style={{ background: "rgb(var(--arena-raised))", borderColor: "rgb(var(--arena-border))" }}
        title={status?.logDir}
      >
        <span
          className={`inline-block h-[9px] w-[9px] rounded-full ${
            ui.pulse ? "animate-pulse" : ""
          }`}
          style={{ background: ui.dot, boxShadow: `0 0 6px ${ui.dot}` }}
        />
        <span className="font-display text-[12px] font-bold text-arena-text">
          {ui.label}
        </span>
        {detail && (
          <span className="max-w-[160px] truncate text-[11px] text-arena-faint">
            {detail}
          </span>
        )}
      </div>
      <button
        onClick={() => (running ? stop.mutate() : start.mutate(undefined))}
        disabled={busy}
        className="rounded-lg border px-[12px] py-2 text-[12px] font-bold disabled:opacity-60"
        style={{
          background: running ? "rgb(var(--arena-raised))" : "rgb(var(--arena-gold) / 0.12)",
          borderColor: running ? "rgb(var(--arena-border))" : "rgb(var(--arena-gold) / 0.35)",
          color: running ? "rgb(var(--arena-muted))" : "rgb(var(--arena-gold))",
        }}
      >
        {busy ? "…" : running ? "Stop" : "Start watcher"}
      </button>
    </div>
  );
}

function MatchRow({ m }: { m: MatchSummary }) {
  const navigate = useNavigate();
  const del = useDeleteMatch();
  const annotate = useUpdateAnnotation(m.id);
  const { data: guides } = useGuides();
  const guide = findMatchGuide(guides, m.bracket, m.friendlyComp, m.enemyComp);
  const badge = outcomeBadge(m.winner);
  const [notesOpen, setNotesOpen] = useState(false);
  const [draft, setDraft] = useState(m.notes);

  const onDelete = (e: MouseEvent) => {
    e.stopPropagation();
    if (window.confirm(`Delete this match (${m.friendlyComp} vs ${m.enemyComp})? This cannot be undone.`)) {
      del.mutate(m.id);
    }
  };

  // Flagging for the first time opens the notes box right away so both a
  // quick flag-only click and a flag-with-notes flow work off one button;
  // once flagged, the same button just re-opens the box to edit notes
  // (unflagging happens from inside the box, see "Remove flag" below).
  const onToggleFlag = (e: MouseEvent) => {
    e.stopPropagation();
    if (!m.flagged) {
      annotate.mutate({ flagged: true });
      setDraft(m.notes);
      setNotesOpen(true);
      return;
    }
    setNotesOpen((open) => {
      if (!open) setDraft(m.notes);
      return !open;
    });
  };

  const saveNotes = () => {
    if (draft !== m.notes) annotate.mutate({ notes: draft });
  };

  const onRemoveFlag = (e: MouseEvent) => {
    e.stopPropagation();
    annotate.mutate({ flagged: false });
    setNotesOpen(false);
  };

  return (
    <>
    <div
      onClick={() => navigate(`/matches/${m.id}`)}
      className="group grid min-w-[980px] cursor-pointer grid-cols-[54px_92px_minmax(0,1.6fr)_minmax(0,1fr)_60px_70px_72px_92px_70px] items-center gap-[10px] border-b border-arena-rowline px-4 py-[13px] text-[13px] hover:bg-arena-raised"
    >
      <div>
        <span
          className="inline-block w-[34px] rounded py-[3px] text-center font-display text-[12px] font-extrabold"
          style={{ background: badge.background, color: badge.color }}
          title={badge.title}
        >
          {badge.label}
        </span>
      </div>
      <div className="font-display text-[12px] text-arena-muted">
        {matchDate(m.date, m.time)}
      </div>
      <div className="flex min-w-0 items-center gap-[5px] overflow-hidden">
        <span className="flex flex-shrink-0 gap-[2px]">
          {teamPlayers(m, "friendly").map((p) => (
            <ClassGlyph key={p.guid} cls={p.class} title={p.name} />
          ))}
        </span>
        <span className="flex-shrink-0 text-[12px] font-bold text-arena-gold">
          {m.friendlyComp}
        </span>
        <span className="flex-shrink-0 text-[11px] text-arena-faint">vs</span>
        <span className="flex flex-shrink-0 gap-[2px]">
          {teamPlayers(m, "enemy").map((p) => (
            <ClassGlyph key={p.guid} cls={p.class} title={p.name} />
          ))}
        </span>
        <span className="flex-shrink-0 text-[12px] font-semibold">
          {m.enemyComp}
        </span>
      </div>
      <div className="truncate text-[12px] text-arena-dim">{m.map}</div>
      <div className="font-display text-[12px] text-arena-muted">
        {clock(m.duration)}
      </div>
      <div className="font-display text-[12px] text-arena-muted">
        {m.bracket}
      </div>
      <div className="font-display text-[12px]">
        {m.rating != null ? (
          <>
            {m.rating}{" "}
            {m.ratingDelta != null && (
              <span style={{ color: m.ratingDelta >= 0 ? "rgb(var(--arena-good))" : "rgb(var(--arena-bad))" }}>
                {m.ratingDelta >= 0 ? "+" : ""}
                {m.ratingDelta}
              </span>
            )}
          </>
        ) : (
          <span className="text-arena-faint">—</span>
        )}
      </div>
      <div className="font-display text-[12px] text-arena-muted">
        {m.mmr != null ? (
          <>
            {m.mmr}
            {m.enemyMmr != null && (
              <span className="text-arena-faint"> / {m.enemyMmr}</span>
            )}
          </>
        ) : (
          <span className="text-arena-faint">—</span>
        )}
      </div>
      <div className="flex items-center justify-end gap-1">
        <a
          href={guide ? `/brain/matchups/${guide.id}` : undefined}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(e) => {
            e.stopPropagation();
            if (!guide) e.preventDefault();
          }}
          aria-disabled={!guide}
          title={guide ? "Open matchup guide" : "No matchup guide for this comp"}
          aria-label={guide ? "Open matchup guide" : "No matchup guide for this comp"}
          className={`flex h-7 w-7 items-center justify-center rounded-md transition group-hover:opacity-100 ${
            guide
              ? "cursor-pointer text-arena-faint opacity-0 hover:bg-arena-raised hover:text-arena-gold"
              : "pointer-events-none cursor-not-allowed text-arena-faint/40 opacity-0"
          }`}
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z" />
            <path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z" />
          </svg>
        </a>
        <button
          onClick={onToggleFlag}
          disabled={annotate.isPending}
          title={m.flagged ? "Edit review notes" : "Flag for review"}
          aria-label={m.flagged ? "Edit review notes" : "Flag for review"}
          className={`flex h-7 w-7 items-center justify-center rounded-md transition disabled:opacity-40 ${
            m.flagged
              ? "text-arena-gold"
              : "text-arena-faint opacity-0 hover:bg-arena-raised group-hover:opacity-100"
          }`}
        >
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill={m.flagged ? "currentColor" : "none"}
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
          </svg>
        </button>
        <button
          onClick={onDelete}
          disabled={del.isPending}
          title="Delete match"
          aria-label="Delete match"
          className="flex h-7 w-7 items-center justify-center rounded-md text-arena-faint opacity-0 transition hover:bg-arena-bad/15 hover:text-arena-bad group-hover:opacity-100 disabled:opacity-40"
        >
          {del.isPending ? (
            <span className="text-[11px]">…</span>
          ) : (
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2m2 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" />
              <line x1="10" y1="11" x2="10" y2="17" />
              <line x1="14" y1="11" x2="14" y2="17" />
            </svg>
          )}
        </button>
      </div>
    </div>
    {notesOpen && (
      <div className="border-b border-arena-rowline bg-arena-raised px-4 py-3">
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={saveNotes}
          onClick={(e) => e.stopPropagation()}
          placeholder="What went wrong or well in this match…"
          rows={2}
          autoFocus
          className="w-full resize-y rounded-lg border border-arena-border bg-arena-panel px-3 py-2 text-[13px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
        />
        <div className="mt-2 flex items-center justify-between">
          <button
            onClick={onRemoveFlag}
            className="text-[11px] font-semibold text-arena-faint hover:text-arena-bad"
          >
            Remove flag
          </button>
          <button
            onClick={(e) => {
              e.stopPropagation();
              saveNotes();
              setNotesOpen(false);
            }}
            className="rounded-md bg-arena-gold px-[10px] py-[5px] text-[11px] font-bold text-[#000000]"
          >
            Done
          </button>
        </div>
      </div>
    )}
    </>
  );
}

const PAGE_SIZES = [25, 50, 100];

export default function Matches() {
  const { data, isLoading, error } = useMatches();
  const upload = useUploadMatch();
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId);
  const fileRef = useRef<HTMLInputElement>(null);
  const [filters, setFilters] = useState<MatchFilters>(defaultMatchFilters);
  const [pageSize, setPageSize] = useState(25);
  const [page, setPage] = useState(1);

  const jobStatus = job.data?.status;
  const analyzing =
    upload.isPending || jobStatus === "pending" || jobStatus === "running";

  const options = useMemo(() => deriveOptions(data ?? []), [data]);
  const visible = useMemo(
    () => sortByDate(applyFilters(data ?? [], filters)),
    [data, filters]
  );
  // Filter/page-size changes reset to page 1; a shrinking result set (e.g.
  // after a delete) just clamps the current page rather than resetting it.
  const set = (key: keyof MatchFilters) => (v: string) => {
    setFilters((f) => ({ ...f, [key]: v }));
    setPage(1);
  };
  const setDateRange = (dateFrom: string, dateTo: string) => {
    setFilters((f) => ({ ...f, dateFrom, dateTo }));
    setPage(1);
  };
  const onPageSizeChange = (n: number) => {
    setPageSize(n);
    setPage(1);
  };

  const pageCount = Math.max(1, Math.ceil(visible.length / pageSize));
  const safePage = Math.min(page, pageCount);
  const paged = visible.slice((safePage - 1) * pageSize, safePage * pageSize);

  return (
    <div className="h-screen overflow-auto px-7 py-6">
      <PageHeader
        title="Match History"
        subtitle="Click a match to open the coaching breakdown"
        right={
          <div className="flex items-center gap-2">
            <WatcherControl />
            <input
              ref={fileRef}
              type="file"
              accept=".txt"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) upload.mutate(f, { onSuccess: (d) => setJobId(d.jobId) });
                e.target.value = "";
              }}
            />
            <button
              onClick={() => fileRef.current?.click()}
              disabled={analyzing}
              className="rounded-lg bg-arena-gold px-[14px] py-2 text-[13px] font-bold text-[#000000] disabled:opacity-60"
            >
              {analyzing ? "Analyzing…" : "+ Upload log"}
            </button>
          </div>
        }
      />

      {analyzing && (
        <div className="mb-4 rounded-lg border border-arena-border bg-arena-panel px-4 py-3 text-[13px] text-arena-dim">
          Analyzing the log — splitting it into matches and running the
          pipeline. They appear below as each finishes.
        </div>
      )}
      {jobStatus === "done" && (
        <div className="mb-4 rounded-lg border border-arena-border bg-arena-panel px-4 py-3 text-[13px] text-arena-dim">
          Analyzed{" "}
          <span className="text-arena-gold">{job.data?.matchCount}</span>{" "}
          match{job.data?.matchCount === 1 ? "" : "es"} from that log.
          {!!job.data?.skippedCount && (
            <>
              {" "}
              <span className="text-arena-gold">{job.data.skippedCount}</span>{" "}
              already imported (skipped).
            </>
          )}
        </div>
      )}
      {jobStatus === "failed" && (
        <div className="mb-4 rounded-lg border border-arena-bad/40 bg-arena-bad/10 px-4 py-3 text-[13px] text-arena-dim">
          <span className="font-display text-arena-bad">Upload failed · </span>
          {job.data?.error}
        </div>
      )}

      {isLoading && <Spinner />}
      {error && <ErrorNote error={error} />}

      {data && data.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-x-5 gap-y-3">
          <DateRangePicker
            from={filters.dateFrom}
            to={filters.dateTo}
            onChange={setDateRange}
          />
          <FilterRow
            label="BRACKET"
            options={options.bracket}
            value={filters.bracket}
            onChange={set("bracket")}
          />
          <CompFilterDropdown
            label="FRIENDLY COMP"
            options={options.friendlyComp}
            value={filters.friendlyComp}
            onChange={set("friendlyComp")}
          />
          <CompFilterDropdown
            label="ENEMY COMP"
            options={options.enemyComp}
            value={filters.enemyComp}
            onChange={set("enemyComp")}
          />
          <FilterRow
            label="OUTCOME"
            options={options.outcome}
            value={filters.outcome}
            onChange={set("outcome")}
          />
          <FilterRow
            label="SEASON"
            options={options.season}
            value={filters.season}
            onChange={set("season")}
          />
          <FilterRow
            label="MAP"
            options={options.map}
            value={filters.map}
            onChange={set("map")}
          />
          <FilterRow
            label="REVIEW"
            options={options.review}
            value={filters.review}
            onChange={set("review")}
          />
        </div>
      )}

      {data && (
        <div className="overflow-x-auto rounded-xl border border-arena-border bg-arena-panel">
          <div className="grid min-w-[980px] grid-cols-[54px_92px_minmax(0,1.6fr)_minmax(0,1fr)_60px_70px_72px_92px_70px] gap-[10px] border-b border-arena-border px-4 py-[11px] font-display text-[10px] tracking-[1px] text-arena-faint">
            <div>RESULT</div>
            <div>DATE</div>
            <div>MATCHUP</div>
            <div>MAP</div>
            <div>TIME</div>
            <div>BRKT</div>
            <div>RATING</div>
            <div>MMR</div>
            <div />
          </div>
          {data.length === 0 && (
            <div className="px-4 py-8 text-[13px] text-arena-muted">
              No matches yet. Run{" "}
              <code className="text-arena-gold">
                python analyze.py logs/WoWCombatLog.txt
              </code>{" "}
              or upload a combat log above.
            </div>
          )}
          {data.length > 0 && visible.length === 0 && (
            <div className="px-4 py-8 text-[13px] text-arena-muted">
              No matches match the current filters.
            </div>
          )}
          {paged.map((m) => (
            <MatchRow key={m.id} m={m} />
          ))}
        </div>
      )}

      {data && visible.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="font-display text-[10px] tracking-[1px] text-arena-faint">
              PER PAGE
            </span>
            <div className="flex gap-[5px]">
              {PAGE_SIZES.map((n) => {
                const active = pageSize === n;
                return (
                  <button
                    key={n}
                    onClick={() => onPageSizeChange(n)}
                    className="rounded-[7px] border px-[11px] py-[5px] text-[12px] font-semibold"
                    style={{
                      background: active ? "rgb(var(--arena-gold) / 0.12)" : "rgb(var(--arena-raised))",
                      borderColor: active ? "rgb(var(--arena-gold) / 0.35)" : "rgb(var(--arena-border))",
                      color: active ? "rgb(var(--arena-gold))" : "rgb(var(--arena-muted))",
                    }}
                  >
                    {n}
                  </button>
                );
              })}
            </div>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-[12px] text-arena-muted">
              {(safePage - 1) * pageSize + 1}–
              {Math.min(safePage * pageSize, visible.length)} of{" "}
              {visible.length}
            </span>
            <div className="flex items-center gap-[5px]">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={safePage <= 1}
                className="rounded-[7px] border px-[11px] py-[5px] text-[12px] font-semibold disabled:opacity-40"
                style={{
                  background: "rgb(var(--arena-raised))",
                  borderColor: "rgb(var(--arena-border))",
                  color: "rgb(var(--arena-muted))",
                }}
              >
                ‹ Prev
              </button>
              <span className="px-2 text-[12px] text-arena-dim">
                Page {safePage} / {pageCount}
              </span>
              <button
                onClick={() => setPage((p) => Math.min(pageCount, p + 1))}
                disabled={safePage >= pageCount}
                className="rounded-[7px] border px-[11px] py-[5px] text-[12px] font-semibold disabled:opacity-40"
                style={{
                  background: "rgb(var(--arena-raised))",
                  borderColor: "rgb(var(--arena-border))",
                  color: "rgb(var(--arena-muted))",
                }}
              >
                Next ›
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
