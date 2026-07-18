import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useChatHistory, useSendChatMessage } from "../../api/hooks";
import type { ChatMessage, ChatSource } from "../../api/types";
import { Markdown, Spinner } from "../../components/ui";
import { clock } from "../../lib/wow";

// Coach Chat: a fixed-width side panel next to the AI Coaching report (see
// Coaching.tsx), not a standalone tab — matches
// frontend_mockup/ArenaMind.dc.html's AI Coaching layout (report ~1.35fr on
// the left, a 404px "Coach Chat · this match in context" panel on the
// right, same suggestion-chip row and message-bubble styling). Wired to the
// real endpoints instead of that mockup's canned keyword-match answers.
//
// Grounded in this match's own coachingContext (match-specific questions)
// plus semantic retrieval over the Brain knowledge base (general questions)
// — see backend/app/chat.py / CHAT_PROMPT_TEMPLATE.md.

/** Starter questions shown until the first message is sent. Two are
 * generic, two fold in this match's own comps (mirrors the mockup's
 * "Trinket usage vs RMP?" / "Best WLD opener?" chips, but derived from the
 * real match instead of hardcoded). Deliberately a plain function, not a
 * hook or endpoint, so swapping this for a backend-suggested/data-driven
 * list later (e.g. generated from the match's detected mistakes) only
 * means changing this one function's body. */
function suggestedQuestions(friendlyComp?: string, enemyComp?: string): string[] {
  const out = ["Why did we lose?", "What was the kill window?"];
  if (enemyComp) out.push(`Trinket usage vs ${enemyComp}?`);
  if (friendlyComp) out.push(`Best ${friendlyComp} opener?`);
  return out;
}

/** Quick prompts for a moment-scoped question (Replay's "Ask AI about …"
 * button set `?t=`) — see useSendChatMessage's atSeconds param. */
const MOMENT_QUESTIONS = ["Explain the situation.", "What did I do wrong here?"];

export default function ChatPanel({
  id,
  friendlyComp,
  enemyComp,
}: {
  id: string;
  friendlyComp?: string;
  enemyComp?: string;
}) {
  const { data, isLoading } = useChatHistory(id);
  const send = useSendChatMessage(id);
  const [draft, setDraft] = useState("");
  const listRef = useRef<HTMLDivElement>(null);

  // A moment to scope questions to (Replay's "Ask AI about …" button sets
  // `?t=`) — sticky across sends until cleared, since Coach Chat has one
  // continuous thread per match, not per-moment sub-threads.
  const [searchParams, setSearchParams] = useSearchParams();
  const tParam = searchParams.get("t");
  const atSeconds = tParam !== null && tParam !== "" ? Number(tParam) : undefined;
  const clearMoment = () => {
    const next = new URLSearchParams(searchParams);
    next.delete("t");
    setSearchParams(next, { replace: true });
  };

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [data?.messages.length, send.isPending]);

  const submit = (text: string) => {
    const message = text.trim();
    if (!message || send.isPending) return;
    setDraft("");
    send.mutate({ message, atSeconds });
  };

  const sendError = send.error instanceof Error ? send.error.message : null;

  return (
    <div className="flex w-[404px] flex-shrink-0 flex-col bg-arena-panel2">
      <div className="flex flex-shrink-0 items-center gap-2 border-b border-arena-border px-4 py-[13px]">
        <span className="h-[7px] w-[7px] rounded-full bg-arena-gold shadow-[0_0_8px_rgb(var(--arena-gold))]" />
        <span className="text-[14px] font-semibold">Coach Chat</span>
        <span className="text-[11px] text-arena-faint">
          · this match in context
        </span>
      </div>

      {isLoading ? (
        <Spinner />
      ) : !data?.available ? (
        <div className="p-4 text-[12.5px] leading-[1.5] text-arena-muted">
          Coach Chat needs Postgres storage and a Voyage AI key for
          retrieval. Set{" "}
          <code className="text-arena-gold">WINCONDITION_STORAGE=postgres</code>{" "}
          and <code className="text-arena-gold">VOYAGE_API_KEY</code> (see{" "}
          <code>.env.example</code>), then reload.
        </div>
      ) : (
        <>
          {atSeconds !== undefined && (
            <div className="flex flex-shrink-0 items-center gap-2 border-b border-arena-border bg-arena-gold/10 px-4 py-2 text-[12px]">
              <span className="text-arena-gold">
                🕐 Asking about {clock(atSeconds)}
              </span>
              <button
                onClick={clearMoment}
                className="ml-auto text-[11px] text-arena-faint hover:text-arena-dim"
              >
                ✕ clear
              </button>
            </div>
          )}

          <div ref={listRef} className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-4">
            {data.messages.length === 0 && !send.isPending && (
              <div className="text-[12.5px] text-arena-muted">
                Ask about this match, or general TBC arena knowledge.
              </div>
            )}
            {data.messages.map((m, i) => (
              <Bubble key={i} message={m} />
            ))}
            {send.isPending && <TypingBubble />}
          </div>

          <div className="flex flex-shrink-0 flex-wrap gap-[6px] px-[13px] pb-2">
            {atSeconds !== undefined &&
              MOMENT_QUESTIONS.map((q) => (
                <button
                  key={q}
                  onClick={() => submit(q)}
                  disabled={send.isPending}
                  className="rounded-2xl border border-arena-gold/35 bg-arena-gold/10 px-[10px] py-[6px] text-[11.5px] text-arena-gold hover:bg-arena-gold/20 disabled:opacity-50"
                >
                  {q}
                </button>
              ))}
            {suggestedQuestions(friendlyComp, enemyComp).map((q) => (
              <button
                key={q}
                onClick={() => submit(q)}
                disabled={send.isPending}
                className="rounded-2xl border border-arena-border2 bg-arena-raised px-[10px] py-[6px] text-[11.5px] text-arena-dim hover:text-arena-gold disabled:opacity-50"
              >
                {q}
              </button>
            ))}
          </div>

          {sendError && (
            <div className="flex-shrink-0 border-t border-arena-rowline px-4 py-2 text-[12px] text-arena-bad">
              {sendError}
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              submit(draft);
            }}
            className="flex flex-shrink-0 gap-2 border-t border-arena-border px-[13px] py-3"
          >
            <input
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Ask the coach about this match…"
              disabled={send.isPending}
              className="min-w-0 flex-1 rounded-lg border border-arena-border2 bg-arena-black px-3 py-[10px] text-[13px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
            />
            <button
              type="submit"
              disabled={send.isPending || !draft.trim()}
              className="flex-shrink-0 rounded-lg bg-arena-gold px-4 text-[13px] font-bold text-[#000000] disabled:opacity-50"
            >
              Send
            </button>
          </form>
        </>
      )}
    </div>
  );
}

/** Where a retrieved kb_documents row can be opened for a closer look, or
 * null if its doc_type has no per-item route (falls back to not rendering a
 * link for that source). class_guide needs {class, spec} out of `metadata`
 * (the same pair `classguides.get_guide()` was called with to build that
 * metadata in the first place, so they're guaranteed to round-trip); the
 * rest only have a whole-page route, not a per-item one, so they link there. */
function sourceHref(source: ChatSource): string | null {
  const meta = source.metadata ?? {};
  switch (source.docType) {
    case "matchup_guide":
      return `/brain/matchups/${source.id}`;
    case "class_guide": {
      const cls = meta.class as string | undefined;
      const spec = meta.spec as string | undefined;
      return cls && spec ? `/brain/classes/${cls}/${spec}` : "/brain/classes";
    }
    case "principle":
      return "/brain/principles";
    case "mistake":
      return "/brain/mistakes";
    case "comp_archetype":
      return "/comps";
    default:
      return null;
  }
}

function Bubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";
  return (
    <div className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
      {isUser && message.atSeconds != null && (
        <div className="mb-1 font-display text-[10px] text-arena-gold/70">
          🕐 {clock(message.atSeconds)}
        </div>
      )}
      <div
        className={`max-w-[88%] rounded-xl px-[13px] py-[10px] text-[13px] leading-[1.5] ${
          isUser
            ? "bg-arena-gold text-[#000000]"
            : "border border-arena-border2 bg-arena-raised text-arena-dim"
        }`}
      >
        {isUser ? message.content : <Markdown text={message.content} />}
        {!isUser && message.sources && message.sources.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-[5px] border-t border-arena-rowline pt-2">
            {message.sources.map((s, i) => {
              const href = sourceHref(s);
              const label = s.title ?? s.docType;
              const badge = (
                <>
                  <span aria-hidden>↗</span> {label}
                </>
              );
              return href ? (
                <a
                  key={i}
                  href={href}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={`Open source ${i + 1}: ${label}`}
                  className="flex items-center gap-1 rounded border border-arena-border2 px-[6px] py-[2px] font-display text-[10px] text-arena-faint hover:border-arena-gold/50 hover:text-arena-gold"
                >
                  {badge}
                </a>
              ) : (
                <span
                  key={i}
                  title={s.content}
                  className="rounded border border-arena-border2 px-[6px] py-[2px] font-display text-[10px] text-arena-faint"
                >
                  {label}
                </span>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

function TypingBubble() {
  return (
    <div className="flex items-center gap-1 px-[2px] py-1">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="h-[6px] w-[6px] animate-pulse rounded-full bg-arena-gold"
          style={{ animationDelay: `${i * 200}ms` }}
        />
      ))}
    </div>
  );
}
