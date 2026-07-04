import { Link } from "react-router-dom";
import { useMatches } from "../api/hooks";
import { ErrorNote, Panel, Spinner } from "../components/ui";
import { clock, matchOutcome, outcomeBadge } from "../lib/wow";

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
  const { data, isLoading, error } = useMatches();

  const total = data?.length ?? 0;
  const outcomes = data?.map((m) => matchOutcome(m.winner)) ?? [];
  const wins = outcomes.filter((o) => o === "win").length;
  const losses = outcomes.filter((o) => o === "loss").length;
  const unknown = outcomes.filter((o) => o === "unknown").length;
  const winRate = total ? Math.round((wins / total) * 100) : 0;
  const avgMistakes = total
    ? (data!.reduce((a, m) => a + m.mistakeCount, 0) / total).toFixed(1)
    : "0";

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
              sub={unknown ? `${wins}W · ${losses}L · ${unknown}?` : `${wins}W · ${losses}L`}
            />
            <Stat
              label="MISTAKES / GAME"
              value={avgMistakes}
              accent="#d8b24a"
              sub="rule-based"
            />
            <Stat
              label="LAST MAP"
              value={data[0]?.bracket ?? "—"}
              sub={data[0]?.map}
            />
          </div>

          <Panel className="overflow-hidden">
            <div className="border-b border-arena-border px-[18px] py-[13px] text-[14px] font-semibold">
              Recent matches
            </div>
            {data.slice(0, 6).map((m) => {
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
            {data.length === 0 && (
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
