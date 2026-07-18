import { Link } from "react-router-dom";
import { useMistakeTaxonomy } from "../api/hooks";
import type { ArenaPrincipleBlock, MistakeCategory, MistakeEntry } from "../api/types";
import { ErrorNote, Panel, PageHeader, Spinner } from "../components/ui";
import { severityColor } from "../lib/wow";

const categoryAnchorId = (n: number) => `mistake-category-${n}`;

function InlineText({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g).filter(Boolean);
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith("**") && p.endsWith("**") ? (
          <strong key={i} className="text-arena-text">
            {p.slice(2, -2)}
          </strong>
        ) : (
          <span key={i}>{p}</span>
        )
      )}
    </>
  );
}

function Blocks({ blocks }: { blocks: ArenaPrincipleBlock[] }) {
  return (
    <div className="flex flex-col gap-[9px]">
      {blocks.map((b, i) =>
        b.type === "bullets" ? (
          <ul key={i} className="flex flex-col gap-[5px] pl-[18px]">
            {b.items.map((it, j) => (
              <li
                key={j}
                className="list-disc text-[13px] leading-relaxed text-arena-dim marker:text-arena-faint"
              >
                <InlineText text={it} />
              </li>
            ))}
          </ul>
        ) : (
          <p key={i} className="text-[13px] leading-relaxed text-arena-dim">
            <InlineText text={b.text} />
          </p>
        )
      )}
    </div>
  );
}

function scrollToCategory(n: number) {
  document
    .getElementById(categoryAnchorId(n))
    ?.scrollIntoView({ behavior: "smooth", block: "start" });
}

function Toc({ categories }: { categories: MistakeCategory[] }) {
  return (
    <div className="sticky top-0 flex w-[230px] flex-shrink-0 flex-col gap-[2px] self-start pt-1">
      <div className="mb-1 font-display text-[10px] tracking-[1.5px] text-arena-faint">
        THE 12 CATEGORIES
      </div>
      {categories.map((c) => (
        <button
          key={c.number}
          onClick={() => scrollToCategory(c.number)}
          className="flex items-start gap-[8px] rounded-md px-[8px] py-[5px] text-left text-[12px] text-arena-muted hover:bg-arena-raised hover:text-arena-dim"
        >
          <span className="font-display text-[10px] text-arena-faint">
            {c.number}
          </span>
          <span className="flex-1">{c.name}</span>
          <span className="font-display text-[10px] text-arena-faint">
            {c.mistakes.length}
          </span>
        </button>
      ))}
    </div>
  );
}

function MistakeCard({ m }: { m: MistakeEntry }) {
  const color = severityColor((m.severity ?? "").toLowerCase());
  return (
    <div
      className="overflow-hidden rounded-[10px] border border-arena-border bg-arena-panel"
      style={{ borderLeft: `3px solid ${color}` }}
    >
      <div className="p-[14px_16px]">
        <div className="mb-[6px] flex items-center gap-[10px]">
          <span className="text-[14px] font-bold text-arena-text">{m.title}</span>
          {m.severity && (
            <span
              className="font-display text-[10px] font-bold tracking-[0.5px]"
              style={{ color }}
            >
              {m.severity.toUpperCase()}
            </span>
          )}
        </div>

        {m.description && (
          <p className="mb-[8px] text-[13px] leading-relaxed text-arena-dim">
            {m.description}
          </p>
        )}

        {m.examples.length > 0 && (
          <div className="mb-[6px]">
            <div className="mb-1 font-display text-[9px] tracking-[1px] text-arena-faint">
              EXAMPLES
            </div>
            <ul className="flex flex-col gap-[3px] pl-[18px]">
              {m.examples.map((ex, i) => (
                <li key={i} className="list-disc text-[12px] text-arena-dim marker:text-arena-faint">
                  {ex}
                </li>
              ))}
            </ul>
          </div>
        )}

        {m.indicators.length > 0 && (
          <div className="mb-[6px]">
            <div className="mb-1 font-display text-[9px] tracking-[1px] text-arena-faint">
              INDICATORS
            </div>
            <ul className="flex flex-col gap-[3px] pl-[18px]">
              {m.indicators.map((ind, i) => (
                <li key={i} className="list-disc text-[12px] text-arena-dim marker:text-arena-faint">
                  {ind}
                </li>
              ))}
            </ul>
          </div>
        )}

        {m.principles.length > 0 && (
          <div className="mt-[8px] flex flex-wrap gap-[6px]">
            {m.principles.map((p, i) => (
              <span
                key={i}
                className="rounded-[6px] border border-arena-gold/30 bg-arena-gold/10 px-[8px] py-[2px] text-[11px] text-arena-gold"
              >
                {p}
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function CategorySection({ category }: { category: MistakeCategory }) {
  return (
    <div id={categoryAnchorId(category.number)} className="scroll-mt-4">
      <div className="mb-3 flex items-center gap-[10px]">
        <span className="flex h-[26px] w-[26px] flex-shrink-0 items-center justify-center rounded-[7px] bg-arena-gold font-display text-[13px] font-extrabold text-[#000000]">
          {category.number}
        </span>
        <div className="text-[15px] font-bold text-arena-text">{category.name}</div>
      </div>
      <div className="flex flex-col gap-[10px]">
        {category.mistakes.map((m) => (
          <MistakeCard key={m.title} m={m} />
        ))}
      </div>
    </div>
  );
}

export default function CommonMistakes() {
  const { data, isLoading, error } = useMistakeTaxonomy();

  return (
    <div className="h-screen overflow-auto px-7 py-6">
      <Link
        to="/brain"
        className="mb-2 flex items-center gap-[6px] text-[13px] text-arena-muted hover:text-arena-dim"
      >
        ‹ Brain
      </Link>
      <PageHeader
        title="Common Mistakes"
        subtitle="The canonical taxonomy of mistake patterns the coach flags most — what the rule-based detector looks for."
      />

      {isLoading && <Spinner />}
      {error && <ErrorNote error={error} />}

      {data && (
        <div className="flex items-start gap-6">
          <Toc categories={data.categories} />
          <div className="flex min-w-0 flex-1 flex-col gap-6">
            <Panel className="p-4">
              <Blocks blocks={data.intro} />
            </Panel>
            {data.categories.map((c) => (
              <CategorySection key={c.number} category={c} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
