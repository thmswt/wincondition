import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useCoaching, useGenerateCoaching } from "../../api/hooks";
import { ErrorNote, Markdown, Panel, Spinner } from "../../components/ui";
import ChatPanel from "./Chat";

// The model reasons from the analyzer's Stage-6 prompt (structured match data) +
// its own TBC knowledge — it never sees the raw log. The call runs through the
// local Claude Code CLI (subscription auth), so no API key is required.

export default function Coaching({
  id,
  friendlyComp,
  enemyComp,
}: {
  id: string;
  friendlyComp?: string;
  enemyComp?: string;
}) {
  const { data, isLoading, error } = useCoaching(id);
  const generate = useGenerateCoaching(id);
  const [showPrompt, setShowPrompt] = useState(false);

  // Coach Chat (right-hand panel) doesn't depend on the report existing —
  // it reasons from the match's coachingContext directly — so it renders
  // alongside the report/loading/error states below rather than being
  // gated by them, matching frontend_mockup/ArenaMind.dc.html's AI
  // Coaching layout (report ~1.35fr left, a fixed chat panel right).
  return (
    <div className="flex min-h-0 flex-1 overflow-hidden">
      <CoachingReport
        data={data}
        isLoading={isLoading}
        error={error}
        generate={generate}
        showPrompt={showPrompt}
        setShowPrompt={setShowPrompt}
      />
      <ChatPanel id={id} friendlyComp={friendlyComp} enemyComp={enemyComp} />
    </div>
  );
}

function CoachingReport({
  data,
  isLoading,
  error,
  generate,
  showPrompt,
  setShowPrompt,
}: {
  data: ReturnType<typeof useCoaching>["data"];
  isLoading: boolean;
  error: unknown;
  generate: ReturnType<typeof useGenerateCoaching>;
  showPrompt: boolean;
  setShowPrompt: (v: (prev: boolean) => boolean) => void;
}) {
  useEffect(() => {
    if (!showPrompt) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowPrompt(() => false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showPrompt, setShowPrompt]);

  if (isLoading) return <Spinner />;
  if (error) return <ErrorNote error={error} />;
  if (!data) return null;

  const report = data.report;
  const genError =
    generate.error instanceof Error ? generate.error.message : null;

  return (
    <div className="min-h-0 flex-1 overflow-auto px-7 py-6">
      <div className="mb-[14px] flex items-center gap-[9px]">
        <span className="h-2 w-2 rounded-full bg-arena-gold shadow-[0_0_9px_rgb(var(--arena-gold))]" />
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
            className="rounded-lg bg-arena-gold px-[14px] py-[7px] text-[12px] font-bold text-[#000000] disabled:opacity-50"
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
          <code>WINCONDITION_CLAUDE_BIN</code>.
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
          Asking AI Coach to analyze the match… this takes a moment.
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
            className="mb-5 rounded-xl border p-[18px]"
            style={{
              borderColor: "rgb(var(--arena-gold) / 0.35)",
              background:
                "linear-gradient(150deg, rgb(var(--arena-raised)), rgb(var(--arena-panel)))",
            }}
          >
            <div className="text-[15px] font-semibold">No report yet.</div>
            <div className="mt-2 text-[13px] leading-[1.55] text-arena-dim">
              The deterministic pipeline already built the full coaching context
              and the exact prompt the model receives — it never sends the raw
              log. Click <span className="text-arena-gold">Generate report</span>{" "}
              to have AI Coach analyze this match.
            </div>
          </div>
        )
      )}

      {showPrompt &&
        data.prompt &&
        createPortal(
          <div
            className="fixed inset-0 z-50 flex items-center justify-center p-6"
            style={{ background: "rgba(0,0,0,0.6)" }}
            onClick={() => setShowPrompt(() => false)}
          >
            <div
              className="flex max-h-[80vh] w-full max-w-[820px] flex-col rounded-xl border shadow-2xl"
              style={{
                borderColor: "rgb(var(--arena-gold) / 0.35)",
                background:
                  "linear-gradient(150deg, rgb(var(--arena-raised)), rgb(var(--arena-panel)))",
              }}
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center justify-between border-b border-arena-rowline px-5 py-3">
                <span className="font-display text-[11px] tracking-[1.5px] text-arena-gold">
                  COACHING PROMPT
                </span>
                <button
                  onClick={() => setShowPrompt(() => false)}
                  className="text-[13px] text-arena-faint hover:text-arena-dim"
                >
                  ✕
                </button>
              </div>
              <pre className="flex-1 overflow-auto whitespace-pre-wrap px-5 py-4 font-mono text-[12px] leading-[1.5] text-arena-dim">
                {data.prompt}
              </pre>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
}
