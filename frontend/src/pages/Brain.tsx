import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useGuides } from "../api/hooks";
import type { MatchupGuide } from "../api/types";
import { ErrorNote, PageHeader, Spinner } from "../components/ui";

const ALL = "All";

function diffColor(d: string): string {
  switch (d.toLowerCase()) {
    case "easy":
      return "#6fae4f";
    case "medium":
      return "#d8b24a";
    case "hard":
      return "#c0392b";
    default:
      return "#ad9670";
  }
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
      <div className="flex flex-wrap gap-[5px]">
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

function GuideRow({ g }: { g: MatchupGuide }) {
  const navigate = useNavigate();
  return (
    <div
      onClick={() => navigate(`/brain/matchups/${g.id}`)}
      className="grid min-w-[720px] cursor-pointer grid-cols-[60px_minmax(0,1fr)_minmax(0,1fr)_80px_minmax(0,2fr)] items-center gap-[10px] border-b border-arena-rowline px-4 py-[13px] text-[13px] hover:bg-arena-raised"
    >
      <div className="font-display text-[12px] text-arena-muted">{g.bracket}</div>
      <div className="flex items-center gap-[6px] truncate">
        <span className="text-[12px] font-bold text-arena-gold">
          {g.friendlyComp}
        </span>
      </div>
      <div className="flex items-center gap-[6px] truncate">
        <span className="text-[11px] text-arena-faint">vs</span>
        <span className="text-[12px] font-semibold">{g.enemyComp}</span>
      </div>
      <div>
        {g.difficulty && (
          <span
            className="inline-block rounded px-[7px] py-[2px] text-[11px] font-bold"
            style={{
              background: `${diffColor(g.difficulty)}22`,
              color: diffColor(g.difficulty),
            }}
          >
            {g.difficulty}
          </span>
        )}
      </div>
      <div className="truncate text-[12px] text-arena-dim">
        {g.winCondition || "—"}
      </div>
    </div>
  );
}

export default function Brain() {
  const { data, isLoading, error } = useGuides();
  const navigate = useNavigate();
  const [bracket, setBracket] = useState(ALL);
  const [friendly, setFriendly] = useState(ALL);
  const [enemy, setEnemy] = useState(ALL);

  const guides = data ?? [];
  const opts = useMemo(() => {
    const uniq = (xs: string[]) => [ALL, ...[...new Set(xs)].sort()];
    return {
      bracket: uniq(guides.map((g) => g.bracket)),
      friendly: uniq(guides.map((g) => g.friendlyComp)),
      enemy: uniq(guides.map((g) => g.enemyComp)),
    };
  }, [guides]);

  const visible = guides.filter(
    (g) =>
      (bracket === ALL || g.bracket === bracket) &&
      (friendly === ALL || g.friendlyComp === friendly) &&
      (enemy === ALL || g.enemyComp === enemy)
  );

  return (
    <div className="h-screen overflow-auto px-7 py-6">
      <Link
        to="/brain"
        className="mb-2 flex items-center gap-[6px] text-[13px] text-arena-muted hover:text-arena-dim"
      >
        ‹ Brain
      </Link>
      <PageHeader
        title="Matchup Guides"
        subtitle="Your coaching knowledge base — feeds the AI coach as retrieval context."
        right={
          <button
            onClick={() => navigate("/brain/matchups/new")}
            className="rounded-lg bg-arena-gold px-[14px] py-2 text-[13px] font-bold text-[#1c1206]"
          >
            + New guide
          </button>
        }
      />

      {isLoading && <Spinner />}
      {error && <ErrorNote error={error} />}

      {data && data.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-x-5 gap-y-3">
          <FilterRow label="BRACKET" options={opts.bracket} value={bracket} onChange={setBracket} />
          <FilterRow label="FRIENDLY" options={opts.friendly} value={friendly} onChange={setFriendly} />
          <FilterRow label="ENEMY" options={opts.enemy} value={enemy} onChange={setEnemy} />
        </div>
      )}

      {data && (
        <div className="overflow-x-auto rounded-xl border border-arena-border bg-arena-panel">
          <div className="grid min-w-[720px] grid-cols-[60px_minmax(0,1fr)_minmax(0,1fr)_80px_minmax(0,2fr)] gap-[10px] border-b border-arena-border px-4 py-[11px] font-display text-[10px] tracking-[1px] text-arena-faint">
            <div>BRKT</div>
            <div>FRIENDLY</div>
            <div>ENEMY</div>
            <div>DIFF</div>
            <div>WIN CONDITION</div>
          </div>
          {data.length === 0 && (
            <div className="px-4 py-8 text-[13px] text-arena-muted">
              No guides yet. Click <span className="text-arena-gold">+ New guide</span>{" "}
              or seed from the addon with{" "}
              <code className="text-arena-gold">
                python -m backend.app.db.seed_guides
              </code>
              .
            </div>
          )}
          {data.length > 0 && visible.length === 0 && (
            <div className="px-4 py-8 text-[13px] text-arena-muted">
              No guides match the current filters.
            </div>
          )}
          {visible.map((g) => (
            <GuideRow key={g.id} g={g} />
          ))}
        </div>
      )}
    </div>
  );
}
