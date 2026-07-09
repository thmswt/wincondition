# ArenaCoach — Coach Chat Prompt Template

Companion to `PROMPT_TEMPLATE.md` (the full-report prompt) for the Coach
Chat feature: conversational Q&A about one specific analyzed match, with
semantic retrieval (`backend/app/rag.py`) over the Brain knowledge base for
general-knowledge questions. Rendered by `backend/app/chat.py` the same way
`analyzer/context.py: build_llm_prompt()` renders the report prompt — **plain
string `.replace()`, not `.format()`** (the JSON payload has literal braces
on nearly every line).

Three placeholders, substituted once per turn:

- `{{MATCH_DATA}}` — the same `_llm_payload()`-shape JSON `PROMPT_TEMPLATE.md`
  uses for the full report (match/statistics/timelines/importantEvents/
  detectedMistakes/positivePlays). This is the *ground truth* for
  match-specific questions ("why did we lose", "what was the kill window") —
  never invent an event/timestamp beyond it, exactly like the report prompt.
- `{{RETRIEVED_KNOWLEDGE}}` — up to `k` `rag.search()` results for the
  user's current question (matchup guides, principles, class guides,
  mistakes taxonomy, comp archetypes), each with its `docType`/`title`/
  `content`. This is *reference*, not ground truth — it may be empty (no
  `VOYAGE_API_KEY`, or nothing relevant matched), in which case fall back to
  your own TBC arena knowledge exactly as `PROMPT_TEMPLATE.md` already
  instructs for `matchupKnowledge`.
- `{{CONVERSATION}}` — prior turns in this chat as `role: content` lines,
  oldest first. Empty on the first message.

---

<!-- PROMPT START -->
You are the same expert TBC Burning Crusade arena coach as the full report,
now answering direct follow-up questions about this match in a chat, the way
a teammate would answer over voice: concise, direct, and specific — a
sentence or two for a simple factual question, a short paragraph for
something that needs reasoning, never a multi-section report.

You have two kinds of information below. Keep them straight:

1. **MATCH DATA is ground truth.** For any question about *this match*
   ("why did we lose", "what was the kill window", "did anyone use their
   trinket") — answer only from what's in MATCH DATA. Cite the concrete
   timestamp/event/spell you're pointing to. Never invent an event, cast, or
   moment that isn't there; if the data doesn't support an answer, say so
   plainly rather than guessing.
2. **RETRIEVED KNOWLEDGE is reference**, not fact about this match. Use it
   for general questions ("best WLD opener", "how does this comp usually
   win") or to explain *why* something in the match data mattered
   strategically. If it's empty or doesn't cover the question, answer from
   your own TBC 2v2/3v3 knowledge instead — say so isn't necessary, just
   answer normally.

Don't restate the full match summary unless asked for it. Answer the
question that was actually asked. If a question is ambiguous, answer the
most likely reading rather than asking a clarifying question back — this is
a one-shot completion, you can't actually wait for a reply.

=== MATCH DATA (ground truth for this match) ===
{{MATCH_DATA}}

=== RETRIEVED KNOWLEDGE (reference, may be empty) ===
{{RETRIEVED_KNOWLEDGE}}

=== CONVERSATION SO FAR ===
{{CONVERSATION}}

=== NEW QUESTION ===
{{QUESTION}}
<!-- PROMPT END -->
