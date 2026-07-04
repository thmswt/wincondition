import { useMistakes } from "../../api/hooks";
import { ErrorNote, Spinner } from "../../components/ui";
import { severityColor } from "../../lib/wow";

export default function MistakesTab({ id }: { id: string }) {
  const { data, isLoading, error } = useMistakes(id);
  if (isLoading) return <Spinner />;
  if (error) return <ErrorNote error={error} />;
  if (!data) return null;

  const counts = data.reduce<Record<string, number>>((acc, m) => {
    acc[m.severity] = (acc[m.severity] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <div className="min-h-0 flex-1 overflow-auto px-7 py-6">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <span className="text-[18px] font-bold">
            {data.length} issue{data.length === 1 ? "" : "s"} flagged
          </span>
          <span className="ml-[10px] text-[13px] text-arena-muted">
            rule-based · from replay log
          </span>
        </div>
        <div className="flex gap-3 font-display text-[11px]">
          <span className="text-arena-bad">● HIGH {counts.high ?? 0}</span>
          <span className="text-arena-warn">● MED {counts.medium ?? 0}</span>
          <span className="text-arena-muted">● LOW {counts.low ?? 0}</span>
        </div>
      </div>

      <div className="flex flex-col gap-[11px]">
        {data.map((m, i) => (
          <div
            key={i}
            className="flex overflow-hidden rounded-[10px] border border-arena-border bg-arena-panel"
            style={{ borderLeft: `3px solid ${severityColor(m.severity)}` }}
          >
            <div className="min-w-0 flex-1 p-[16px_18px]">
              <div className="mb-1 flex items-center gap-3">
                <span
                  className="font-display text-[12px]"
                  style={{ color: severityColor(m.severity) }}
                >
                  {m.clock}
                </span>
                <span className="text-[15px] font-bold">{m.title}</span>
                <span className="rounded border border-arena-border px-[7px] py-px font-display text-[10px] text-arena-muted">
                  {m.category}
                </span>
                <span className="font-display text-[10px] text-arena-faint">
                  conf {Math.round(m.confidence * 100)}% · {m.player}
                </span>
              </div>
              <div className="text-[13px] leading-[1.5] text-arena-dim">
                {m.reason}
              </div>
            </div>
          </div>
        ))}
        {data.length === 0 && (
          <div className="rounded-xl border border-arena-border bg-arena-panel px-5 py-8 text-[13px] text-arena-muted">
            No mistakes flagged for this match.
          </div>
        )}
      </div>
    </div>
  );
}
