/** Small shared presentational primitives, styled to match
 * frontend/src/components/ui.tsx's `arena` palette — same brand, this app is
 * a companion surface to the web dashboard, not a reskin of the
 * design_desktop_app/ mockup's colors. */
import { useState, type ReactNode } from "react";
import { classColor, classIcon, classLetter, iconUrl, type IconSize } from "../lib/wow";

/** Real Wowhead class icon, ringed in the class color — falls back to a
 * plain letter-in-a-box (classes.json's compLetter) if unknown or the image
 * fails to load. Mirrors frontend/src/components/ui.tsx's ClassGlyph
 * exactly (same brand, no shared package between the two apps). */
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
      style={{ width: size, height: size, background: color, fontSize: size * 0.6 }}
    >
      {classLetter(cls)}
    </span>
  );
}

export function Panel({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`rounded-xl border border-arena-border bg-arena-panel ${className}`}>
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
        {subtitle && <div className="text-[13px] text-arena-muted">{subtitle}</div>}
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

/** Dark/Light/System (or any small mutually-exclusive option set) picker —
 * a pill of buttons, mirroring the existing solid-gold "primary action"
 * button style for the selected option. Generic so it isn't tied to the
 * Theme type specifically. Mirrors frontend's copy of this component
 * exactly (no shared package between the two apps — see
 * tailwind.config.js's header comment). */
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

export function Toggle({
  on,
  onChange,
}: {
  on: boolean;
  onChange: (next: boolean) => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      onClick={() => onChange(!on)}
      className={`relative h-[22px] w-[38px] flex-none rounded-full transition-colors ${
        on ? "bg-arena-gold" : "bg-arena-border"
      }`}
    >
      <span
        className="absolute top-[3px] h-4 w-4 rounded-full bg-white transition-all"
        style={{ left: on ? "19px" : "3px" }}
      />
    </button>
  );
}

// CSS variable names (index.css), not hex — so status colors theme-switch
// along with everything else. `color`/`dot` differ for offline/queued
// (muted vs. faint) but match for the rest.
const STATUS_STYLE: Record<string, { color: string; dot: string }> = {
  offline: { color: "--arena-muted", dot: "--arena-faint" },
  online: { color: "--arena-gold", dot: "--arena-gold" },
  recording: { color: "--arena-bad", dot: "--arena-bad" },
  success: { color: "--arena-good", dot: "--arena-good" },
  uploading: { color: "--arena-gold", dot: "--arena-gold" },
  error: { color: "--arena-bad", dot: "--arena-bad" },
  queued: { color: "--arena-muted", dot: "--arena-faint" },
  // Informational, not an error — e.g. a match uploaded before ArenaAnalytics
  // had flushed its SavedVariables file yet (Watcher.tsx's "Combat log only").
  partial: { color: "--arena-faint", dot: "--arena-faint" },
};

export function StatusDot({ kind, pulse = false }: { kind: string; pulse?: boolean }) {
  const style = STATUS_STYLE[kind] ?? STATUS_STYLE.offline;
  return (
    <span
      className="inline-block h-[9px] w-[9px] flex-none rounded-full"
      style={{
        background: `rgb(var(${style.dot}))`,
        animation: pulse ? "pulse 1.1s ease-in-out infinite" : undefined,
      }}
    />
  );
}

export function Badge({ kind, children }: { kind: string; children: ReactNode }) {
  const style = STATUS_STYLE[kind] ?? STATUS_STYLE.offline;
  return (
    <span
      className="whitespace-nowrap rounded px-2 py-[3px] text-[11px] font-semibold"
      style={{ color: `rgb(var(${style.color}))`, background: `rgb(var(${style.color}) / 0.15)` }}
    >
      {children}
    </span>
  );
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-lg border border-arena-bad/40 bg-arena-bad/10 p-3 text-[12.5px] text-arena-dim">
      <span className="font-display text-arena-bad">Error · </span>
      {children}
    </div>
  );
}
