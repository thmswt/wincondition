import { Fragment, type ReactNode, useState } from "react";
import { useCoaching, useGenerateCoaching } from "../../api/hooks";
import { ErrorNote, Panel, Spinner } from "../../components/ui";

// The model reasons from the analyzer's Stage-6 prompt (structured match data) +
// its own TBC knowledge — it never sees the raw log. The call runs through the
// local Claude Code CLI (subscription auth), so no API key is required.

/** Minimal Markdown renderer for the report subset: ##/### headings, - bullets,
 *  **bold**, and paragraphs. Builds React nodes (no HTML injection). */
function inline(text: string): ReactNode {
  return text.split("**").map((seg, i) =>
    i % 2 === 1 ? <strong key={i} className="text-arena-text">{seg}</strong> : (
      <Fragment key={i}>{seg}</Fragment>
    )
  );
}

function Markdown({ text }: { text: string }) {
  const out: ReactNode[] = [];
  let bullets: string[] = [];
  const flush = () => {
    if (!bullets.length) return;
    out.push(
      <ul key={`ul${out.length}`} className="my-2 ml-5 list-disc space-y-1">
        {bullets.map((b, i) => (
          <li key={i}>{inline(b)}</li>
        ))}
      </ul>
    );
    bullets = [];
  };

  for (const raw of text.split("\n")) {
    const line = raw.replace(/\s+$/, "");
    if (/^###\s/.test(line)) {
      flush();
      out.push(
        <h4 key={out.length} className="mt-4 mb-1 font-display text-[13px] tracking-wide text-arena-gold">
          {inline(line.replace(/^###\s/, ""))}
        </h4>
      );
    } else if (/^##\s/.test(line)) {
      flush();
      out.push(
        <h3 key={out.length} className="mt-5 mb-2 font-display text-[15px] font-bold tracking-wide text-arena-gold">
          {inline(line.replace(/^##\s/, ""))}
        </h3>
      );
    } else if (/^\s*[-*]\s/.test(line)) {
      bullets.push(line.replace(/^\s*[-*]\s/, ""));
    } else if (line.trim() === "") {
      flush();
    } else {
      flush();
      out.push(
        <p key={out.length} className="my-2 leading-[1.6]">
          {inline(line)}
        </p>
      );
    }
  }
  flush();
  return <div className="text-[13px] text-arena-dim">{out}</div>;
}

export default function Coaching({ id }: { id: string }) {
  const { data, isLoading, error } = useCoaching(id);
  const generate = useGenerateCoaching(id);
  const [showPrompt, setShowPrompt] = useState(false);

  if (isLoading) return <Spinner />;
  if (error) return <ErrorNote error={error} />;
  if (!data) return null;

  const report = data.report;
  const genError =
    generate.error instanceof Error ? generate.error.message : null;

  return (
    <div className="min-h-0 flex-1 overflow-auto px-7 py-6">
      <div className="mb-[14px] flex items-center gap-[9px]">
        <span className="h-2 w-2 rounded-full bg-arena-gold shadow-[0_0_9px_#d9b15a]" />
        <span className="font-display text-[11px] tracking-[1.5px] text-arena-gold">
          AI COACHING REPORT
        </span>
        <span className="font-display text-[11px] text-arena-faint">
          · {report ? `${report.model}` : "not yet generated"}
        </span>
        <div className="ml-auto flex items-center gap-2">
          {data.prompt && (
            <button
              onClick={() => setShowPrompt((v) => !v)}
              className="rounded-lg border border-arena-border2 px-3 py-[6px] text-[12px] text-arena-muted hover:text-arena-dim"
            >
              ⌗ {showPrompt ? "Hide" : "View"} prompt
            </button>
          )}
          <button
            onClick={() => generate.mutate(!!report)}
            disabled={generate.isPending || !data.llmAvailable}
            title={
              data.llmAvailable
                ? undefined
                : "Claude Code CLI not found on the server"
            }
            className="rounded-lg bg-arena-gold px-[14px] py-[7px] text-[12px] font-bold text-[#1c1206] disabled:opacity-50"
          >
            {generate.isPending
              ? "Generating…"
              : report
              ? "Regenerate"
              : "Generate report"}
          </button>
        </div>
      </div>

      {!data.llmAvailable && !report && (
        <div className="mb-5 rounded-lg border border-arena-border bg-arena-panel px-4 py-3 text-[13px] text-arena-muted">
          The server can't reach an LLM. Coaching runs through the local{" "}
          <code className="text-arena-gold">claude</code> CLI (Claude Pro/Max
          subscription) — install Claude Code and sign in, or set{" "}
          <code>ARENACOACH_CLAUDE_BIN</code>.
        </div>
      )}

      {genError && (
        <div className="mb-5 rounded-lg border border-arena-bad/40 bg-arena-bad/10 px-4 py-3 text-[13px] text-arena-dim">
          <span className="font-display text-arena-bad">Generation failed · </span>
          {genError}
        </div>
      )}

      {generate.isPending && (
        <div className="mb-5 text-[13px] text-arena-muted">
          Asking {data.model} to analyze the match… this takes a moment.
        </div>
      )}

      {report ? (
        <Panel className="mb-5 p-5">
          <Markdown text={report.text} />
          <div className="mt-4 border-t border-arena-rowline pt-3 font-display text-[10px] tracking-wide text-arena-faint">
            {report.model} · {new Date(report.generatedAt).toLocaleString()}
          </div>
        </Panel>
      ) : (
        !generate.isPending && (
          <div
            className="mb-5 rounded-xl border border-[#6b5226] p-[18px]"
            style={{ background: "linear-gradient(150deg,#2a2012,#1a1510)" }}
          >
            <div className="text-[15px] font-semibold">No report yet.</div>
            <div className="mt-2 text-[13px] leading-[1.55] text-arena-dim">
              The deterministic pipeline already built the full coaching context
              and the exact prompt the model receives — it never sends the raw
              log. Click <span className="text-arena-gold">Generate report</span>{" "}
              to have {data.model} analyze this match.
            </div>
          </div>
        )
      )}

      {showPrompt && data.prompt && (
        <Panel className="mb-5 p-4">
          <pre className="max-h-[480px] overflow-auto whitespace-pre-wrap font-mono text-[12px] leading-[1.5] text-arena-dim">
            {data.prompt}
          </pre>
        </Panel>
      )}
    </div>
  );
}
