import { Link } from "react-router-dom";
import { useArenaPrinciples } from "../api/hooks";
import type { ArenaPrincipleBlock, ArenaPrincipleEntry } from "../api/types";
import { ErrorNote, Panel, PageHeader, Spinner } from "../components/ui";

const anchorId = (n: number) => `principle-${n}`;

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

function scrollToPrinciple(n: number) {
  document
    .getElementById(anchorId(n))
    ?.scrollIntoView({ behavior: "smooth", block: "start" });
}

function Toc({ principles }: { principles: ArenaPrincipleEntry[] }) {
  return (
    <div className="sticky top-0 flex w-[230px] flex-shrink-0 flex-col gap-[2px] self-start pt-1">
      <div className="mb-1 font-display text-[10px] tracking-[1.5px] text-arena-faint">
        THE 25 PRINCIPLES
      </div>
      {principles.map((p) => (
        <button
          key={p.number}
          onClick={() => scrollToPrinciple(p.number)}
          className="flex items-start gap-[8px] rounded-md px-[8px] py-[5px] text-left text-[12px] text-arena-muted hover:bg-arena-raised hover:text-arena-dim"
        >
          <span className="font-display text-[10px] text-arena-faint">
            {p.number}
          </span>
          <span>{p.title}</span>
        </button>
      ))}
    </div>
  );
}

function PrincipleCard({ p }: { p: ArenaPrincipleEntry }) {
  return (
    <Panel id={anchorId(p.number)} className="scroll-mt-4 p-4">
      <div className="mb-3 flex items-center gap-[10px]">
        <span className="flex h-[26px] w-[26px] flex-shrink-0 items-center justify-center rounded-[7px] bg-arena-gold font-display text-[13px] font-extrabold text-[#1c1206]">
          {p.number}
        </span>
        <div className="text-[15px] font-bold text-arena-text">{p.title}</div>
      </div>
      <Blocks blocks={p.blocks} />
    </Panel>
  );
}

export default function ArenaPrinciples() {
  const { data, isLoading, error } = useArenaPrinciples();

  return (
    <div className="h-screen overflow-auto px-7 py-6">
      <Link
        to="/brain"
        className="mb-2 flex items-center gap-[6px] text-[13px] text-arena-muted hover:text-arena-dim"
      >
        ‹ Brain
      </Link>
      <PageHeader
        title="Arena Principles"
        subtitle="Core concepts that apply every game — the foundation the AI coach reasons from."
      />

      {isLoading && <Spinner />}
      {error && <ErrorNote error={error} />}

      {data && (
        <div className="flex items-start gap-6">
          <Toc principles={data.principles} />
          <div className="flex min-w-0 flex-1 flex-col gap-4">
            <Panel className="p-4">
              <Blocks blocks={data.intro} />
            </Panel>
            {data.principles.map((p) => (
              <PrincipleCard key={p.number} p={p} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
