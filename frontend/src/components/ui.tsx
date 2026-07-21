// Small shared presentational primitives shared across pages. Tailwind-only,
// using the `arena` palette from tailwind.config.js.
import { Fragment, useState, type ReactNode } from "react";
import { iconUrl, type IconSize } from "../lib/icons";
import { classColor, classIcon, classLetter } from "../lib/wow";

export function Panel({
  children,
  className = "",
  id,
}: {
  children: ReactNode;
  className?: string;
  id?: string;
}) {
  return (
    <div
      id={id}
      className={`rounded-xl border border-arena-border bg-arena-panel ${className}`}
    >
      {children}
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  right,
}: {
  title: string;
  subtitle?: string;
  right?: ReactNode;
}) {
  return (
    <div className="mb-5 flex items-start justify-between">
      <div>
        <div className="text-[22px] font-bold">{title}</div>
        {subtitle && (
          <div className="text-[13px] text-arena-muted">{subtitle}</div>
        )}
      </div>
      {right}
    </div>
  );
}

export function Label({ children }: { children: ReactNode }) {
  return (
    <div className="font-display text-[10px] uppercase tracking-[1.5px] text-arena-faint">
      {children}
    </div>
  );
}

/** Class glyph chip — the real Wowhead class icon, e.g. Warlock's
 * classicon_warlock, ringed in the class color. Falls back to a plain
 * letter-in-a-box (e.g. an "L" in Warlock purple) if the icon is unknown or
 * fails to load. */
export function ClassGlyph({
  cls,
  size = 15,
  iconSize = "small",
  title,
}: {
  cls: string | null;
  size?: number;
  iconSize?: IconSize;
  title?: string;
}) {
  const icon = classIcon(cls);
  const color = classColor(cls);
  const [failed, setFailed] = useState(false);

  if (icon && !failed) {
    return (
      <img
        src={iconUrl(icon, iconSize)}
        alt={cls ?? ""}
        title={title ?? cls ?? undefined}
        loading="lazy"
        onError={() => setFailed(true)}
        className="flex-shrink-0 rounded object-cover"
        style={{ width: size, height: size, border: `1.5px solid ${color}` }}
      />
    );
  }

  return (
    <span
      title={title ?? cls ?? undefined}
      className="flex flex-shrink-0 items-center justify-center rounded font-display font-extrabold text-[#000000]"
      style={{
        width: size,
        height: size,
        background: color,
        fontSize: size * 0.6,
      }}
    >
      {classLetter(cls)}
    </span>
  );
}

/** Dark/Light/System (or any small mutually-exclusive option set) picker —
 * a pill of buttons, mirroring the existing solid-gold "primary action"
 * button style for the selected option. Generic so it isn't tied to the
 * Theme type specifically. Mirrors client's copy of this component exactly
 * (no shared package between the two apps — see tailwind.config.js's
 * header comment). */
export function ThemeSegmented<T extends string>({
  value,
  onChange,
  options,
}: {
  value: T;
  onChange: (next: T) => void;
  options: Array<{ value: T; label: string }>;
}) {
  return (
    <div
      role="radiogroup"
      className="inline-flex gap-[2px] rounded-lg border border-arena-border2 bg-arena-black p-[3px]"
    >
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          role="radio"
          aria-checked={value === opt.value}
          onClick={() => onChange(opt.value)}
          className={`rounded-md px-3 py-[6px] text-[12px] font-semibold transition-colors ${
            value === opt.value
              ? "bg-arena-gold text-[#000000]"
              : "text-arena-faint hover:text-arena-dim"
          }`}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="p-8 font-display text-[12px] tracking-wide text-arena-faint">
      {label}
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <div className="m-6 rounded-lg border border-arena-bad/40 bg-arena-bad/10 p-4 text-[13px] text-arena-dim">
      <span className="font-display text-arena-bad">Error · </span>
      {msg}
    </div>
  );
}

/** Inline `**bold**` within an otherwise-plain line. Shared by `Markdown`
 * below and anything else rendering short LLM-generated text (e.g. a chat
 * bubble) that doesn't need full block-level parsing. */
function inline(text: string): ReactNode {
  return text.split("**").map((seg, i) =>
    i % 2 === 1 ? (
      <strong key={i} className="text-arena-text">
        {seg}
      </strong>
    ) : (
      <Fragment key={i}>{seg}</Fragment>
    )
  );
}

/** A `| cell | cell |` row split into trimmed cell strings (outer pipes
 * optional, matching how GFM tables are actually written in practice). */
function splitTableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());
}

/** A table's second line: cells of only `-`/`:` (the header/body divider),
 * e.g. `| --- | :--: | ---: |`. */
function isTableSeparator(line: string): boolean {
  const cells = splitTableRow(line);
  return cells.length > 0 && cells.every((c) => /^:?-+:?$/.test(c));
}

function isTableRow(line: string): boolean {
  return line.includes("|") && line.trim().length > 1;
}

/** Minimal Markdown renderer for LLM-generated text: ##/### headings,
 * - bullets, **bold**, `| a | b |` tables, and paragraphs. Builds React
 * nodes directly (no HTML injection) — deliberately not a full Markdown
 * parser, just the subset the coaching report and Coach Chat prompts are
 * instructed to produce. Used by both `Coaching.tsx` (the full report) and
 * `Chat.tsx` (chat replies). */
export function Markdown({ text }: { text: string }) {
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

  const lines = text.split("\n").map((raw) => raw.replace(/\s+$/, ""));
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (
      isTableRow(line) &&
      i + 1 < lines.length &&
      isTableSeparator(lines[i + 1])
    ) {
      flush();
      const header = splitTableRow(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && isTableRow(lines[i])) {
        rows.push(splitTableRow(lines[i]));
        i += 1;
      }
      out.push(
        <div key={`table${out.length}`} className="my-3 overflow-x-auto">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr>
                {header.map((h, hi) => (
                  <th
                    key={hi}
                    className="border-b border-arena-rowline px-2 py-1 font-display text-[11px] tracking-wide text-arena-gold"
                  >
                    {inline(h)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, ri) => (
                <tr key={ri} className="border-b border-arena-rowline">
                  {r.map((c, ci) => (
                    <td key={ci} className="px-2 py-1 align-top">
                      {inline(c)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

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
    i += 1;
  }
  flush();
  return <div className="text-[13px] text-arena-dim">{out}</div>;
}
