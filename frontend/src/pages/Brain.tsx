import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useGuides } from "../api/hooks";
import type { MatchupGuide } from "../api/types";
import { ClassGlyph, ErrorNote, PageHeader, Spinner } from "../components/ui";
import { downloadText, guidesToLua, guidesToMarkdown } from "../lib/guideExport";
import { CLASS_LETTER, COMP_ORDER } from "../lib/wow_data.generated";
import { classColor } from "../lib/wow";

const ALL = "All";

function titleCase(s: string): string {
  return s.charAt(0) + s.slice(1).toLowerCase();
}

/** "ANY" (the guide doesn't care about that side's comp) always matches; a
 * concrete comp code (e.g. "HD") matches when it contains every selected
 * class letter — an empty selection matches everything. */
function compMatches(comp: string, letters: string[]): boolean {
  if (comp.toUpperCase() === "ANY") return true;
  const upper = comp.toUpperCase();
  return letters.every((l) => upper.includes(l));
}

function isAny(comp: string): boolean {
  return comp.toUpperCase() === "ANY";
}

const SPECIFIC_ONLY = "Specific comps only";

function diffColorVar(d: string): string {
  switch (d.toLowerCase()) {
    case "easy":
      return "--arena-good";
    case "medium":
      return "--arena-warn";
    case "hard":
      return "--arena-bad";
    default:
      return "--arena-muted";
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

/** Multi-select class picker for the Friendly/Enemy comp filters — same look
 * as the Class & Talent Guides class picker, but toggling membership in a
 * set instead of navigating to a single selection. Which side a click adds
 * to is decided by which row you clicked in (a separate FRIENDLY row and a
 * separate ENEMY row), not by any mode toggle. */
function ClassFilterRow({
  label,
  selected,
  onToggle,
}: {
  label: string;
  selected: string[];
  onToggle: (letter: string) => void;
}) {
  return (
    <div>
      <div className="mb-2 font-display text-[10px] tracking-[1.5px] text-arena-faint">
        {label}
      </div>
      <div className="flex flex-wrap gap-[7px]">
        {COMP_ORDER.map((clsId) => {
          const letter = CLASS_LETTER[clsId];
          const active = selected.includes(letter);
          const color = classColor(clsId);
          return (
            <button
              key={clsId}
              onClick={() => onToggle(letter)}
              className="flex items-center gap-[7px] rounded-[9px] border px-[10px] py-[7px]"
              style={{
                background: active ? `${color}1f` : "rgb(var(--arena-panel))",
                borderColor: active ? `${color}80` : "rgb(var(--arena-gold) / 0.16)",
              }}
            >
              <ClassGlyph cls={clsId} size={18} />
              <span
                className="text-[12px] font-semibold"
                style={{ color: active ? color : "rgb(var(--arena-dim))" }}
              >
                {titleCase(clsId)}
              </span>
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
              background: `rgb(var(${diffColorVar(g.difficulty)}) / 0.13)`,
              color: `rgb(var(${diffColorVar(g.difficulty)}))`,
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
  const [specific, setSpecific] = useState(ALL);
  const [friendlyClasses, setFriendlyClasses] = useState<string[]>([]);
  const [enemyClasses, setEnemyClasses] = useState<string[]>([]);

  const guides = data ?? [];
  const opts = useMemo(() => {
    const uniq = (xs: string[]) => [ALL, ...[...new Set(xs)].sort()];
    return { bracket: uniq(guides.map((g) => g.bracket)) };
  }, [guides]);

  const toggle = (setter: typeof setFriendlyClasses) => (letter: string) =>
    setter((prev) =>
      prev.includes(letter) ? prev.filter((l) => l !== letter) : [...prev, letter]
    );

  const visible = guides.filter(
    (g) =>
      (bracket === ALL || g.bracket === bracket) &&
      (specific === ALL || (!isAny(g.friendlyComp) && !isAny(g.enemyComp))) &&
      compMatches(g.friendlyComp, friendlyClasses) &&
      compMatches(g.enemyComp, enemyClasses)
  );

  const exportBase = bracket === ALL ? "matchup-guides" : `matchup-guides-${bracket}`;
  const exportMarkdown = () =>
    downloadText(`${exportBase}.md`, guidesToMarkdown(visible), "text/markdown");
  const exportLua = () =>
    downloadText(`${exportBase}.lua`, guidesToLua(visible), "text/plain");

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
          <div className="flex items-center gap-2">
            <button
              onClick={exportMarkdown}
              disabled={visible.length === 0}
              title="Export the filtered guides as Markdown"
              className="rounded-lg border border-arena-border2 bg-arena-raised px-[12px] py-2 text-[13px] font-semibold text-arena-dim transition hover:text-arena-gold disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:text-arena-dim"
            >
              Export .md
            </button>
            <button
              onClick={exportLua}
              disabled={visible.length === 0}
              title="Export the filtered guides as the addon's Lua strategy DB"
              className="rounded-lg border border-arena-border2 bg-arena-raised px-[12px] py-2 text-[13px] font-semibold text-arena-dim transition hover:text-arena-gold disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:text-arena-dim"
            >
              Export .lua
            </button>
            <button
              onClick={() => navigate("/brain/matchups/new")}
              className="rounded-lg bg-arena-gold px-[14px] py-2 text-[13px] font-bold text-[#1c1206]"
            >
              + New guide
            </button>
          </div>
        }
      />

      {isLoading && <Spinner />}
      {error && <ErrorNote error={error} />}

      {data && data.length > 0 && (
        <div className="mb-5 flex flex-col gap-4">
          <div className="flex flex-wrap gap-x-5 gap-y-3">
            <FilterRow label="BRACKET" options={opts.bracket} value={bracket} onChange={setBracket} />
            <FilterRow
              label="COMPS"
              options={[ALL, SPECIFIC_ONLY]}
              value={specific}
              onChange={setSpecific}
            />
          </div>
          <ClassFilterRow
            label="FRIENDLY COMP CONTAINS"
            selected={friendlyClasses}
            onToggle={toggle(setFriendlyClasses)}
          />
          <ClassFilterRow
            label="ENEMY COMP CONTAINS"
            selected={enemyClasses}
            onToggle={toggle(setEnemyClasses)}
          />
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
