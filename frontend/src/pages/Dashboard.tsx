import { Link } from "react-router-dom";
import { useDashboardStats, useRecentMatches } from "../api/hooks";
import { ErrorNote, Panel, Spinner } from "../components/ui";
import { clock, outcomeBadge } from "../lib/wow";

const RECENT_COUNT = 6;

function Stat({
  label,
  value,
  sub,
  accent,
}: {
  label: string;
  value: string;
  sub?: string;
  accent?: string;
}) {
  return (
    <Panel className="p-4">
      <div className="font-display text-[11px] tracking-[1px] text-arena-muted">
        {label}
      </div>
      <div
        className="mt-[6px] text-[30px] font-extrabold"
        style={accent ? { color: accent } : undefined}
      >
        {value}
      </div>
      {sub && <div className="text-[12px] text-arena-muted">{sub}</div>}
    </Panel>
  );
}

export default function Dashboard() {
  const stats = useDashboardStats();
  const recent = useRecentMatches(RECENT_COUNT);

  const isLoading = stats.isLoading || recent.isLoading;
  const error = stats.error ?? recent.error;
  const data = stats.data;

  const total = data?.total ?? 0;
  const winRate = data ? Math.round(data.winRate * 100) : 0;
  const avgMistakes = data ? data.avgMistakes.toFixed(1) : "0";
  const last = recent.data?.[0];

  return (
    <div className="h-screen overflow-auto px-8 py-6">
      <div className="mb-1 text-[22px] font-bold">Dashboard</div>
      <div className="mb-6 text-[13px] text-arena-muted">
        Tracking your analyzed matches · {total} game{total === 1 ? "" : "s"}
      </div>

      {isLoading && <Spinner />}
      {error && <ErrorNote error={error} />}

      {data && (
        <>
          <div className="mb-6 grid grid-cols-2 gap-[14px] md:grid-cols-4">
            <Stat label="MATCHES" value={String(total)} sub="analyzed" />
            <Stat
              label="WIN RATE"
              value={`${winRate}%`}
              sub={
                data.unknown
                  ? `${data.wins}W · ${data.losses}L · ${data.unknown}?`
                  : `${data.wins}W · ${data.losses}L`
              }
            />
            <Stat
              label="MISTAKES / GAME"
              value={avgMistakes}
              accent="rgb(var(--arena-warn))"
              sub="rule-based"
            />
            <Stat label="LAST MAP" value={last?.bracket ?? "—"} sub={last?.map} />
          </div>

          <Panel className="overflow-hidden">
            <div className="border-b border-arena-border px-[18px] py-[13px] text-[14px] font-semibold">
              Recent matches
            </div>
            {(recent.data ?? []).map((m) => {
              const badge = outcomeBadge(m.winner);
              return (
                <Link
                  key={m.id}
                  to={`/matches/${m.id}`}
                  className="flex items-center gap-3 border-b border-arena-rowline px-[18px] py-3 text-[13px] hover:bg-arena-raised"
                >
                  <span
                    className="w-[34px] text-center font-display text-[12px] font-extrabold"
                    style={{ color: badge.color }}
                    title={badge.title}
                  >
                    {badge.label}
                  </span>
                  <span className="font-bold text-arena-gold">
                    {m.friendlyComp}
                  </span>
                  <span className="text-arena-faint">vs</span>
                  <span className="font-semibold">{m.enemyComp}</span>
                  <span className="flex-1 truncate text-arena-dim">
                    {m.map}
                  </span>
                  <span className="font-display text-arena-muted">
                    {clock(m.duration)}
                  </span>
                  <span className="font-display text-arena-warn">
                    {m.mistakeCount} flags
                  </span>
                </Link>
              );
            })}
            {total === 0 && (
              <div className="px-[18px] py-8 text-[13px] text-arena-muted">
                No matches yet — analyze a combat log to get started.
              </div>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}
