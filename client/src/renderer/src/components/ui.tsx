/** Small shared presentational primitives, styled to match
 * frontend/src/components/ui.tsx's `arena` palette — same brand, this app is
 * a companion surface to the web dashboard, not a reskin of the
 * design_desktop_app/ mockup's colors. */
import type { ReactNode } from "react";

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
      className="relative h-[22px] w-[38px] flex-none rounded-full transition-colors"
      style={{ background: on ? "#c9a86a" : "#3a2e1c" }}
    >
      <span
        className="absolute top-[3px] h-4 w-4 rounded-full bg-white transition-all"
        style={{ left: on ? "19px" : "3px" }}
      />
    </button>
  );
}

const STATUS_STYLE: Record<string, { color: string; dot: string }> = {
  offline: { color: "#ad9670", dot: "#7a6647" },
  online: { color: "#d9b15a", dot: "#d9b15a" },
  recording: { color: "#c0392b", dot: "#c0392b" },
  success: { color: "#6fae4f", dot: "#6fae4f" },
  uploading: { color: "#d9b15a", dot: "#d9b15a" },
  error: { color: "#c0392b", dot: "#c0392b" },
  queued: { color: "#ad9670", dot: "#7a6647" },
};

export function StatusDot({ kind, pulse = false }: { kind: string; pulse?: boolean }) {
  const style = STATUS_STYLE[kind] ?? STATUS_STYLE.offline;
  return (
    <span
      className="inline-block h-[9px] w-[9px] flex-none rounded-full"
      style={{ background: style.dot, animation: pulse ? "pulse 1.1s ease-in-out infinite" : undefined }}
    />
  );
}

export function Badge({ kind, children }: { kind: string; children: ReactNode }) {
  const style = STATUS_STYLE[kind] ?? STATUS_STYLE.offline;
  return (
    <span
      className="rounded px-2 py-[3px] text-[11px] font-semibold"
      style={{ color: style.color, background: `${style.color}26` }}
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
