import { type MouseEvent, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  useDeleteMatch,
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
import { clock, matchDate, outcomeBadge } from "../lib/wow";
import {
  applyFilters,
  deriveOptions,
  EMPTY_FILTERS,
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
                background: active ? "rgba(217,177,90,0.12)" : "#241c14",
                borderColor: active ? "rgba(217,177,90,0.35)" : "#3a2e1c",
                color: active ? "#d9b15a" : "#ad9670",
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

const WATCHER_UI: Record<
  WatcherStatus["state"],
  { label: string; dot: string; pulse: boolean }
> = {
  offline: { label: "Watcher off", dot: "#6b5a3e", pulse: false },
  online: { label: "Watching", dot: "#6fae4f", pulse: false },
  recording: { label: "Recording", dot: "#c0392b", pulse: true },
};

function WatcherControl() {
  const { data: status } = useWatcherStatus();
  const start = useStartWatcher();
  const stop = useStopWatcher();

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
        style={{ background: "#241c14", borderColor: "#3a2e1c" }}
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
          background: running ? "#241c14" : "rgba(217,177,90,0.12)",
          borderColor: running ? "#3a2e1c" : "rgba(217,177,90,0.35)",
          color: running ? "#ad9670" : "#d9b15a",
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
      className="group grid min-w-[800px] cursor-pointer grid-cols-[54px_92px_minmax(0,1.6fr)_minmax(0,1fr)_60px_70px_70px] items-center gap-[10px] border-b border-arena-rowline px-4 py-[13px] text-[13px] hover:bg-arena-raised"
    >
      <div>
        <span
          className="inline-block w-[34px] rounded py-[3px] text-center font-display text-[12px] font-extrabold"
          style={{ background: badge.background, color: badge.color }}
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
      <div className="flex items-center justify-end gap-1">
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
            className="rounded-md bg-arena-gold px-[10px] py-[5px] text-[11px] font-bold text-[#1c1206]"
          >
            Done
          </button>
        </div>
      </div>
    )}
    </>
  );
}

export default function Matches() {
  const { data, isLoading, error } = useMatches();
  const upload = useUploadMatch();
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId);
  const fileRef = useRef<HTMLInputElement>(null);
  const [filters, setFilters] = useState<MatchFilters>(EMPTY_FILTERS);

  const jobStatus = job.data?.status;
  const analyzing =
    upload.isPending || jobStatus === "pending" || jobStatus === "running";

  const options = useMemo(() => deriveOptions(data ?? []), [data]);
  const visible = useMemo(
    () => applyFilters(data ?? [], filters),
    [data, filters]
  );
  const set = (key: keyof MatchFilters) => (v: string) =>
    setFilters((f) => ({ ...f, [key]: v }));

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
              className="rounded-lg bg-arena-gold px-[14px] py-2 text-[13px] font-bold text-[#1c1206] disabled:opacity-60"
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
          <FilterRow
            label="BRACKET"
            options={options.bracket}
            value={filters.bracket}
            onChange={set("bracket")}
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
          <div className="grid min-w-[800px] grid-cols-[54px_92px_minmax(0,1.6fr)_minmax(0,1fr)_60px_70px_70px] gap-[10px] border-b border-arena-border px-4 py-[11px] font-display text-[10px] tracking-[1px] text-arena-faint">
            <div>RESULT</div>
            <div>DATE</div>
            <div>MATCHUP</div>
            <div>MAP</div>
            <div>TIME</div>
            <div>BRKT</div>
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
          {visible.map((m) => (
            <MatchRow key={m.id} m={m} />
          ))}
        </div>
      )}
    </div>
  );
}
