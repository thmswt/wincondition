// Export the currently filtered "Matchup Guides" as Markdown or as the
// addon's Lua strategy-DB format. Mirrors two existing Python generators so
// the shapes stay a faithful round-trip with the rest of the pipeline:
//   - Markdown: db/generate_matchup_markdown.py's `_render()`
//   - Lua:      WinCondition/Matchups/Data/Matchups*.lua, parsed back by
//               backend/app/db/seed_guides.py
import type { MatchupGuide } from "../api/types";

function markdownGuide(g: MatchupGuide): string {
  const lines = [`# ${g.friendlyComp} vs ${g.enemyComp}`, ""];
  if (g.difficulty) lines.push(`**Difficulty:** ${g.difficulty}`, "");
  if (g.winCondition) lines.push(`**Win condition:** ${g.winCondition}`, "");
  // Kill order reads as a single arrow chain, not a bullet list - it's an
  // ordered priority, and a chain communicates that at a glance.
  if (g.killOrder.length) lines.push(`**Kill order:** ${g.killOrder.join(" → ")}`, "");
  for (const [key, label] of [
    ["dangers", "Dangers"],
    ["opener", "Opener"],
    ["notes", "Notes"],
  ] as const) {
    const items = g[key];
    if (items.length) {
      lines.push(`**${label}:**`);
      lines.push(...items.map((x) => `- ${x}`));
      lines.push("");
    }
  }
  return lines.join("\n").trimEnd() + "\n";
}

/** Guides, in table order, as one Markdown document separated by `---` rules. */
export function guidesToMarkdown(guides: MatchupGuide[]): string {
  return guides.map(markdownGuide).join("\n---\n\n");
}

function luaString(s: string): string {
  return `"${s.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
}

function luaList(items: string[]): string {
  return `{ ${items.map(luaString).join(", ")} }`;
}

function luaGuide(g: MatchupGuide): string {
  const key = `${g.friendlyComp}_vs_${g.enemyComp}`;
  const lines = [`    [${luaString(key)}] = {`];
  if (g.difficulty) lines.push(`        difficulty = ${luaString(g.difficulty)},`);
  if (g.winCondition) lines.push(`        winCondition = ${luaString(g.winCondition)},`);
  if (g.killOrder.length) lines.push(`        kill_order = ${luaList(g.killOrder)},`);
  if (g.dangers.length) lines.push(`        dangers = ${luaList(g.dangers)},`);
  if (g.opener.length) lines.push(`        opener = ${luaList(g.opener)},`);
  if (g.notes.length) lines.push(`        notes = ${luaList(g.notes)},`);
  lines.push("    },");
  return lines.join("\n");
}

/**
 * Guides grouped into one `AC:RegisterMatchups("<bracket>", { ... })` block
 * per bracket present in the filtered set, in the addon's `Matchups*.lua`
 * shape (round-trips through backend/app/db/seed_guides.py's parser).
 */
export function guidesToLua(guides: MatchupGuide[]): string {
  const byBracket = new Map<string, MatchupGuide[]>();
  for (const g of guides) {
    const list = byBracket.get(g.bracket);
    if (list) list.push(g);
    else byBracket.set(g.bracket, [g]);
  }

  const header = [
    "--[[",
    "    WinCondition - exported matchup guides",
    "]]",
    "",
    "local _, ns = ...",
    "local AC = ns.AC",
    "",
  ].join("\n");

  const blocks = [...byBracket.entries()].map(
    ([bracket, gs]) =>
      `AC:RegisterMatchups(${luaString(bracket)}, {\n\n${gs
        .map(luaGuide)
        .join("\n")}\n})`
  );

  return `${header}\n${blocks.join("\n\n")}\n`;
}

/** Trigger a client-side download of generated text (Markdown/Lua export). */
export function downloadText(filename: string, content: string, mime: string): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
