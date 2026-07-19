import { useEffect, useState, type ReactNode } from "react";
import {
  actions,
  useAllMatches,
  useConfig,
  useUploadHistory,
  useWatcherStatus,
} from "../lib/ipc";
import { Badge, Panel, PageHeader, StatusDot, ThemeSegmented } from "../components/ui";
import type { MatchSummary, UploadRecord, WatcherState } from "@shared/types";

const STATE_LABEL: Record<WatcherState, string> = {
  offline: "Stopped",
  online: "Watching",
  recording: "Recording",
};

const STATE_HINT: Record<WatcherState, string> = {
  offline: "Not watching your combat log.",
  online: "Watching for an arena match to begin.",
  recording: "An arena match is being recorded.",
};

function formatTime(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

const UPLOAD_BADGE: Record<UploadRecord["status"], { kind: string; label: string }> = {
  queued: { kind: "queued", label: "Queued" },
  uploading: { kind: "uploading", label: "Uploading…" },
  success: { kind: "success", label: "Uploaded" },
  error: { kind: "error", label: "Failed" },
};

/** Combat-log-only matches aren't a failure — ArenaAnalytics only flushes
 * its SavedVariables file on an in-game /reload or exit, so a match
 * uploaded before that just isn't in the file yet. The backend catches
 * these up automatically the next time a fresh snapshot arrives (see
 * backend/app/ingest.py's backfill) — no action needed from the user, and
 * no re-upload. */
const NOT_ENRICHED_HINT =
  "Uploaded from the combat log only — ArenaAnalytics hadn't saved this " +
  "match's data yet (it only writes on /reload or exiting WoW). This will " +
  "fill in automatically next time it does; no action needed.";

type HistoryMode = "session" | "all";

const HISTORY_MODE_OPTIONS: Array<{ value: HistoryMode; label: string }> = [
  { value: "session", label: "This session" },
  { value: "all", label: "All matches" },
];

function matchResultBadge(winner: string | null): { kind: string; label: string } {
  switch (winner?.toLowerCase()) {
    case "friendly":
      return { kind: "success", label: "Win" };
    case "enemy":
      return { kind: "error", label: "Loss" };
    default:
      return { kind: "queued", label: "Unknown" };
  }
}

function openInWeb(frontendUrl: string, matchId: string): void {
  window.open(`${frontendUrl.replace(/\/+$/, "")}/matches/${matchId}`, "_blank");
}

export default function Watcher() {
  const status = useWatcherStatus();
  const uploads = useUploadHistory();
  const [config] = useConfig();
  const state = status?.state ?? "offline";

  const [mode, setMode] = useState<HistoryMode>("session");
  const allMatches = useAllMatches();
  const refreshAllMatches = allMatches.refresh;
  useEffect(() => {
    // Only hits the backend once the user actually asks for this view, not
    // just because Watcher.tsx happens to be mounted.
    if (mode === "all") void refreshAllMatches();
  }, [mode, refreshAllMatches]);

  return (
    <div className="h-full overflow-auto px-8 pb-6">
      <PageHeader
        title="Combat Log Watcher"
        subtitle="Watching for arena matches in your WoW Logs folder."
      />

      <div className="flex gap-4">
        <Panel className="flex flex-1 items-center gap-4 p-5">
          <div className="flex h-11 w-11 flex-none items-center justify-center rounded-full bg-arena-raised">
            <StatusDot kind={state} pulse={state === "recording"} />
          </div>
          <div className="flex-1">
            <Label>Status</Label>
            <div className="mt-[2px] text-[17px] font-bold">{STATE_LABEL[state]}</div>
            <div className="mt-[2px] text-[12px] text-arena-muted">
              {status?.error ? (
                status.error
              ) : status?.message ? (
                status.message
              ) : state === "recording" && status?.current ? (
                <>
                  <span className="font-display text-arena-gold">
                    {status.current.map}
                  </span>{" "}
                  <span className="text-arena-faint">
                    since {formatTime(status.current.startedAt)}
                  </span>
                </>
              ) : (
                STATE_HINT[state]
              )}
            </div>
          </div>
          <button
            onClick={() => (state === "offline" ? actions.startWatching() : actions.stopWatching())}
            className={`flex-none rounded-lg px-5 py-3 text-[13px] font-bold ${
              state === "offline"
                ? "bg-arena-gold text-[#000000]"
                : "border border-arena-border bg-arena-raised text-arena-dim"
            }`}
          >
            {state === "offline" ? "Start watcher" : "Stop watcher"}
          </button>
        </Panel>

        <Panel className="w-[230px] flex-none p-5">
          <Label>Session</Label>
          <Row label="Matches seen" value={status?.matchesSeen ?? 0} />
          <Row label="Uploaded" value={status?.uploadedCount ?? 0} />
          <Row
            label="Failed"
            value={status?.failedCount ?? 0}
            valueClassName={status?.failedCount ? "text-arena-bad" : undefined}
          />
          <Row label="Queued" value={status?.queuedCount ?? 0} />
        </Panel>
      </div>

      <div className="mt-6">
        <div className="mb-2 flex items-center justify-between">
          <div className="font-display text-[10px] uppercase tracking-[1.5px] text-arena-gold">
            Match Upload History
          </div>
          <div className="flex items-center gap-3">
            {mode === "all" && (
              <span className="text-[11.5px] text-arena-faint">
                {allMatches.loading
                  ? "Loading…"
                  : allMatches.error
                  ? allMatches.error
                  : `${allMatches.matches.length} matches`}
              </span>
            )}
            {mode === "session" && (
              <span className="text-[11.5px] text-arena-faint">{uploads.length} matches</span>
            )}
            <ThemeSegmented value={mode} onChange={setMode} options={HISTORY_MODE_OPTIONS} />
          </div>
        </div>

        {mode === "session" ? (
          <Panel className="overflow-hidden">
            <div className="grid grid-cols-[1fr_140px_90px_230px] bg-arena-panel2 px-4 py-[10px] text-[10.5px] uppercase tracking-[0.06em] text-arena-muted">
              <span>Match</span>
              <span>Started</span>
              <span>Lines</span>
              <span>Status</span>
            </div>
            {uploads.length === 0 && (
              <div className="px-4 py-6 text-[13px] text-arena-muted">
                No matches recorded yet — start the watcher to begin.
              </div>
            )}
            {uploads.map((u) => (
              <div
                key={u.id}
                className="grid grid-cols-[1fr_140px_90px_230px] items-center border-t border-arena-rowline px-4 py-3 text-[12.5px]"
              >
                <span className="truncate font-display text-arena-dim">{u.map}</span>
                <span className="text-arena-muted">{formatTime(u.startedAt)}</span>
                <span className="text-arena-muted">{u.lineCount}</span>
                <div className="flex items-center gap-2">
                  <Badge kind={UPLOAD_BADGE[u.status].kind}>{UPLOAD_BADGE[u.status].label}</Badge>
                  {config?.arenaAnalyticsPath &&
                    u.status === "success" &&
                    (u.enrichedCount ?? 0) < (u.matchCount ?? 0) && (
                      <span title={NOT_ENRICHED_HINT}>
                        <Badge kind="partial">Combat log only</Badge>
                      </span>
                    )}
                  {u.status === "error" && (
                    <button
                      onClick={() => actions.retryUpload(u.id)}
                      className="text-[11.5px] font-semibold text-arena-gold hover:text-arena-gold/80"
                    >
                      Retry
                    </button>
                  )}
                  {config?.frontendUrl && u.matchIds.length > 0 && (
                    <button
                      onClick={() => openInWeb(config.frontendUrl, u.matchIds[0])}
                      title="Open in web app"
                      className="text-[12px] text-arena-faint hover:text-arena-gold"
                    >
                      ↗
                    </button>
                  )}
                </div>
              </div>
            ))}
          </Panel>
        ) : (
          <Panel className="overflow-hidden">
            <div className="grid grid-cols-[1fr_1.4fr_100px_70px] bg-arena-panel2 px-4 py-[10px] text-[10.5px] uppercase tracking-[0.06em] text-arena-muted">
              <span>Map</span>
              <span>Comp</span>
              <span>Result</span>
              <span></span>
            </div>
            {!allMatches.loading && !allMatches.error && allMatches.matches.length === 0 && (
              <div className="px-4 py-6 text-[13px] text-arena-muted">
                No matches uploaded yet.
              </div>
            )}
            {allMatches.matches.map((m: MatchSummary) => {
              const result = matchResultBadge(m.winner);
              return (
                <div
                  key={m.id}
                  className="grid grid-cols-[1fr_1.4fr_100px_70px] items-center border-t border-arena-rowline px-4 py-3 text-[12.5px]"
                >
                  <span className="truncate font-display text-arena-dim">{m.map ?? "—"}</span>
                  <span className="truncate text-arena-muted">
                    {m.friendlyComp ?? "—"}{" "}
                    <span className="text-arena-faint">vs</span> {m.enemyComp ?? "—"}
                  </span>
                  <Badge kind={result.kind}>{result.label}</Badge>
                  {config?.frontendUrl && (
                    <button
                      onClick={() => openInWeb(config.frontendUrl, m.id)}
                      title="Open in web app"
                      className="justify-self-start text-[12px] text-arena-faint hover:text-arena-gold"
                    >
                      Open ↗
                    </button>
                  )}
                </div>
              );
            })}
          </Panel>
        )}
      </div>
    </div>
  );
}

function Label({ children }: { children: ReactNode }) {
  return (
    <div className="font-display text-[10px] uppercase tracking-[1.5px] text-arena-faint">
      {children}
    </div>
  );
}

function Row({
  label,
  value,
  valueClassName,
}: {
  label: string;
  value: string | number;
  valueClassName?: string;
}) {
  return (
    <div className="mt-2 flex items-center justify-between text-[13px]">
      <span className="text-arena-muted">{label}</span>
      <span className={`font-semibold ${valueClassName ?? ""}`}>{value}</span>
    </div>
  );
}
