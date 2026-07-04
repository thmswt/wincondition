// Wowhead-style spell tooltip + the icons that trigger it.
//
// A single tooltip element is portalled to <body> and follows the cursor; icons
// call into the provider on hover. Styling mirrors the dark Wowhead spell
// tooltip (gold title, white stat lines, yellow effect text). Data comes from
// spells.json (resolved client-side), so this works offline — no power.js.
import {
  createContext,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import type { SpellRecord } from "../api/types";
import { iconUrl, schoolColor, type IconSize } from "../lib/icons";

interface TipPayload {
  rec?: SpellRecord | null;
  title: string;
  sub?: string; // context line, e.g. "Buff" or "2:08 · cast"
}

interface TipState extends TipPayload {
  x: number;
  y: number;
}

interface TooltipApi {
  show: (p: TipPayload, e: { clientX: number; clientY: number }) => void;
  move: (e: { clientX: number; clientY: number }) => void;
  hide: () => void;
}

const TooltipCtx = createContext<TooltipApi | null>(null);

export function TooltipProvider({ children }: { children: ReactNode }) {
  const [tip, setTip] = useState<TipState | null>(null);

  const api = useMemo<TooltipApi>(
    () => ({
      show: (p, e) => setTip({ ...p, x: e.clientX, y: e.clientY }),
      move: (e) => setTip((t) => (t ? { ...t, x: e.clientX, y: e.clientY } : t)),
      hide: () => setTip(null),
    }),
    []
  );

  return (
    <TooltipCtx.Provider value={api}>
      {children}
      {tip && createPortal(<TooltipView tip={tip} />, document.body)}
    </TooltipCtx.Provider>
  );
}

function useTooltip(): TooltipApi {
  const ctx = useContext(TooltipCtx);
  if (!ctx) throw new Error("useTooltip must be used within <TooltipProvider>");
  return ctx;
}

function castLabel(rec: SpellRecord): string {
  if (rec.castTime == null || rec.castTime === 0) return "Instant";
  return `${rec.castTime} sec cast`;
}

function TooltipView({ tip }: { tip: TipState }) {
  const { rec, title, sub, x, y } = tip;
  // Offset from the cursor, clamped so the box stays on-screen.
  const W = 270;
  const left = Math.min(x + 16, window.innerWidth - W - 8);
  const top = Math.min(y + 18, window.innerHeight - 200);

  return (
    <div
      style={{ position: "fixed", left, top, width: W, zIndex: 9999, pointerEvents: "none" }}
    >
      <div className="rounded-[3px] border border-[#3f3f46] bg-[#06070a]/95 p-[10px] shadow-[0_8px_24px_rgba(0,0,0,0.6)]">
        <div className="text-[14px] font-semibold leading-tight text-[#ffd100]">
          {title}
        </div>

        {rec && (
          <div className="mt-[5px] space-y-[2px] text-[12px] text-[#e6e6e6]">
            {(rec.cost || rec.range != null) && (
              <div className="flex justify-between gap-3">
                <span>{rec.cost ?? ""}</span>
                <span>{rec.range != null ? `${rec.range} yd range` : ""}</span>
              </div>
            )}
            <div className="flex justify-between gap-3">
              <span>{castLabel(rec)}</span>
              <span>
                {rec.cooldown != null ? `${rec.cooldown} sec cooldown` : ""}
              </span>
            </div>
            {rec.duration != null && (
              <div className="text-[#9d9d9d]">Lasts {rec.duration} sec</div>
            )}
            {rec.description && (
              <div className="mt-[5px] text-[12px] leading-snug text-[#ffd100]">
                {rec.description}
              </div>
            )}
          </div>
        )}

        {!rec && (
          <div className="mt-1 text-[12px] text-[#9d9d9d]">
            No tooltip data in the spell DB.
          </div>
        )}

        {sub && (
          <div className="mt-[6px] border-t border-[#2a2a30] pt-[5px] font-display text-[11px] text-[#82c5ff]">
            {sub}
          </div>
        )}
      </div>
    </div>
  );
}

/** A spell icon (img from the Wowhead CDN) that shows the tooltip on hover. */
export function SpellIcon({
  rec,
  name,
  size,
  px,
  ring,
  sub,
  dimmed = false,
  stacks,
}: {
  rec: SpellRecord | null | undefined;
  /** Fallback display name when the spell isn't in the DB. */
  name: string;
  size: IconSize;
  px: number;
  /** Border color; defaults to the spell's school color. */
  ring?: string;
  sub?: string;
  /** Darken (e.g. ability on cooldown). */
  dimmed?: boolean;
  /** Current stack count; only rendered as a badge when > 1. */
  stacks?: number;
}) {
  const { show, move, hide } = useTooltip();
  const border = ring ?? schoolColor(rec?.school);
  const tipSub = stacks && stacks > 1 ? `${sub ?? ""} · ${stacks} stacks`.trim() : sub;
  return (
    <div
      className="relative flex-shrink-0"
      style={{ width: px, height: px }}
      onMouseEnter={(e) => show({ rec, title: rec?.name ?? name, sub: tipSub }, e)}
      onMouseMove={move}
      onMouseLeave={hide}
    >
      <img
        src={iconUrl(rec?.icon, size)}
        alt={rec?.name ?? name}
        loading="lazy"
        className="block h-full w-full rounded-[3px] object-cover"
        style={{
          border: `1.5px solid ${dimmed ? "#2c2418" : border}`,
          cursor: "help",
          filter: dimmed ? "grayscale(0.85) brightness(0.4)" : "none",
          opacity: dimmed ? 0.65 : 1,
        }}
      />
      {stacks && stacks > 1 && (
        <span
          className="pointer-events-none absolute -bottom-[3px] -right-[3px] rounded-[3px] px-[3px] font-display text-[10px] font-extrabold leading-[13px] text-white"
          style={{
            background: "#000",
            border: "1px solid rgba(255,255,255,0.35)",
          }}
        >
          {stacks}
        </span>
      )}
    </div>
  );
}
