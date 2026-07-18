import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useReplay, useSpells } from "../../api/hooks";
import type {
  ArenaEvent,
  CastEvent,
  Player,
  ReplayPayload,
  SnapshotPlayer,
  SpellIndex,
  SpellRecord,
  StateSnapshot,
} from "../../api/types";
import { ErrorNote, Spinner } from "../../components/ui";
import { SpellIcon, TooltipProvider } from "../../components/SpellTooltip";
import { classColor, clock, factionIcon, powerColor } from "../../lib/wow";
import { classCooldownKit, specDisplayName, COOLDOWN_CATEGORY_ORDER } from "../../lib/specs";

const SPEEDS = [1, 2, 4, 8];
const ROW_H = 28; // px; the highlight band + auto-scroll assume a fixed row height

// Every player carries a PvP trinket; the DB record is an icon-less stub, so we
// render a generic medallion icon and darken it while on its shared cooldown.
const TRINKET_REC: SpellRecord = {
  name: "PvP Trinket",
  icon: "inv_jewelry_trinketpvp_01",
  cooldown: 120,
  description:
    "Removes all movement-impairing and loss-of-control effects. Shares a 2 min cooldown.",
};

// Race (ArenaAnalytics-derived, ARF >= 1.9) -> TBC racial ability name. All
// ten are already curated in reference/spells.json (icon/cooldown/description
// come from there, same as any other spell) — matched by name rather than
// spell id since some (e.g. Troll's Berserking, Orc's Blood Fury) have
// multiple near-identical id variants across specs/ranks that all share one
// display name in the combat log. Cross-checked against sArena's TBC-specific
// racial table (Data/Racials.lua), notably Night Elf's Shadowmeld using the
// TBC-only 10s-cooldown version, not modern Shadowmeld's 120s.
const RACIAL_BY_RACE: Record<string, string> = {
  Human: "Perception",
  Undead: "Will of the Forsaken",
  Gnome: "Escape Artist",
  Dwarf: "Stoneform",
  Orc: "Blood Fury",
  Tauren: "War Stomp",
  Troll: "Berserking",
  "Blood Elf": "Arcane Torrent",
  Draenei: "Gift of the Naaru",
  "Night Elf": "Shadowmeld",
};

const emptyIndex: SpellIndex = { byId: new Map(), byName: new Map() };

export default function Replay({ id }: { id: string }) {
  const { data, isLoading, error } = useReplay(id);
  const spells = useSpells();
  if (isLoading || spells.isLoading) return <Spinner label="Loading replay…" />;
  if (error) return <ErrorNote error={error} />;
  if (!data) return null;
  return (
    <TooltipProvider>
      <ReplayInner id={id} data={data} spells={spells.data ?? emptyIndex} />
    </TooltipProvider>
  );
}

function ReplayInner({
  id,
  data,
  spells,
}: {
  id: string;
  data: ReplayPayload;
  spells: SpellIndex;
}) {
  const navigate = useNavigate();
  const snaps = data.stateSnapshots;
  const last = snaps.length - 1;
  const [idx, setIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);

  const snap = snaps[idx];
  const tNow = snap?.t ?? 0;
  const duration = snaps[last]?.t ?? data.metadata.duration;

  // Friendly columns first, then enemy. Memoized so the matrix body's memo holds.
  const players = useMemo(
    () => [
      ...data.metadata.players.filter((p) => p.team === "friendly"),
      ...data.metadata.players.filter((p) => p.team === "enemy"),
    ],
    [data.metadata.players]
  );

  // One row per second; matrix cells are the full cast timeline.
  const rows = useMemo(
    () => buildMatrix(data.castTimeline, players, duration),
    [data.castTimeline, players, duration]
  );

  // Per-player cooldown usage (intervals) + trinket usage, for the header.
  const cooldowns = useMemo(
    () => buildCooldowns(data.arenaEvents),
    [data.arenaEvents]
  );
  const trinketUses = useMemo(
    () => buildTrinketUses(data.arenaEvents, data.castTimeline, spells),
    [data.arenaEvents, data.castTimeline, spells]
  );
  const racialUses = useMemo(
    () => buildRacialUses(data.castTimeline, players, spells),
    [data.castTimeline, players, spells]
  );

  // The header shows a player's full class(+spec) cooldown kit, not just what
  // fired this match — real usage (from `cooldowns`) supplies on-cooldown
  // timing; kit entries never cast this match just show as always-ready.
  const cooldownDisplay = useMemo(() => {
    const out: Record<string, CooldownUse[]> = {};
    for (const p of players) {
      const real = cooldowns[p.name] ?? [];
      const seen = new Set(real.map((cu) => cu.spell));
      const merged = [...real];
      for (const spell of classCooldownKit(p.class, p.spec)) {
        if (!seen.has(spell)) merged.push({ spell, spellId: null, uses: [] });
      }
      merged.sort((a, b) => {
        const ca = spells.byName.get(a.spell.toLowerCase())?.cooldownCategory as
          | string
          | undefined;
        const cb = spells.byName.get(b.spell.toLowerCase())?.cooldownCategory as
          | string
          | undefined;
        const oa = COOLDOWN_CATEGORY_ORDER[ca ?? ""] ?? 9;
        const ob = COOLDOWN_CATEGORY_ORDER[cb ?? ""] ?? 9;
        return oa - ob || a.spell.localeCompare(b.spell);
      });
      out[p.name] = merged;
    }
    return out;
  }, [players, cooldowns, spells]);

  // Position bounds across the whole match → normalize world coords onto the map.
  const bounds = useMemo(() => posBounds(snaps), [snaps]);

  // Advance one snapshot (~1s of match time) per tick, scaled by speed.
  useEffect(() => {
    if (!playing) return;
    const handle = window.setInterval(() => {
      setIdx((i) => {
        if (i >= last) {
          setPlaying(false);
          return last;
        }
        return i + 1;
      });
    }, 1000 / speed);
    return () => window.clearInterval(handle);
  }, [playing, speed, last]);

  // Jump the cursor to the snapshot nearest a clicked time (stable for the memo).
  const seekTo = useCallback(
    (t: number) => {
      let i = snaps.findIndex((s) => s.t >= t);
      if (i < 0) i = snaps.length - 1;
      else if (i > 0 && Math.abs(snaps[i - 1].t - t) <= Math.abs(snaps[i].t - t))
        i = i - 1;
      setIdx(i);
    },
    [snaps]
  );

  const activeRow = Math.min(rows.length - 1, Math.floor(tNow));
  const scrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTop = Math.max(0, activeRow * ROW_H - el.clientHeight / 2 + ROW_H / 2);
  }, [activeRow]);

  const ticks = useMemo(() => keyTicks(data.arenaEvents, duration), [
    data.arenaEvents,
    duration,
  ]);
  const cols = `64px repeat(${players.length}, minmax(0,1fr))`;

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-arena-black">
      {/* transport bar */}
      <div className="flex flex-shrink-0 items-center gap-[14px] border-b border-arena-border bg-arena-panel2 px-[22px] py-[11px]">
        <button
          onClick={() => setIdx(0)}
          className="flex h-8 w-8 items-center justify-center rounded-[7px] border border-arena-border2 bg-arena-raised text-[12px] text-arena-dim"
          title="Restart"
        >
          ⏮
        </button>
        <button
          onClick={() => setPlaying((p) => !p)}
          className="flex h-10 w-10 items-center justify-center rounded-[9px] bg-arena-gold text-[15px] text-[#000000] shadow-[0_0_16px_rgb(var(--arena-gold)/0.4)]"
        >
          {playing ? "⏸" : "▶"}
        </button>
        <button
          onClick={() => setIdx((i) => Math.min(last, i + 1))}
          className="flex h-8 w-8 items-center justify-center rounded-[7px] border border-arena-border2 bg-arena-raised text-[12px] text-arena-dim"
          title="Step forward"
        >
          ⏭
        </button>
        <div className="min-w-[84px] font-display text-[14px]">
          <span className="text-arena-gold">{clock(tNow)}</span>
          <span className="text-arena-faint"> / {clock(duration)}</span>
        </div>
        <button
          onClick={() =>
            navigate(`/matches/${id}/ai?t=${Math.round(tNow)}`)
          }
          title="Start an AI Coach chat about this moment"
          className="flex items-center gap-[6px] rounded-[7px] border border-arena-border2 bg-arena-raised px-[11px] py-[6px] font-display text-[12px] text-arena-dim hover:text-arena-gold"
        >
          💬 Ask AI about {clock(tNow)}
        </button>
        <button
          onClick={() =>
            setSpeed((s) => SPEEDS[(SPEEDS.indexOf(s) + 1) % SPEEDS.length])
          }
          className="rounded-[7px] border border-arena-border2 bg-arena-raised px-[11px] py-[6px] font-display text-[12px] text-arena-dim"
        >
          {speed}x
        </button>
        <div className="relative flex flex-1 flex-col gap-[3px]">
          <input
            type="range"
            min={0}
            max={last}
            step={1}
            value={idx}
            onChange={(e) => setIdx(Number(e.target.value))}
            className="h-[6px] w-full cursor-pointer"
          />
          <div className="relative h-2">
            {ticks.map((k, i) => (
              <button
                key={i}
                onClick={() => seekTo(k.t)}
                title={k.title}
                className="absolute top-0 h-2 w-[2px] -translate-x-px cursor-pointer rounded-[1px] hover:h-3 hover:w-[3px]"
                style={{ left: `${k.left}%`, background: k.color }}
              />
            ))}
          </div>
        </div>
      </div>

      {/* body: cast matrix (left) + positioning minimap (right) */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <div className="flex min-w-0 flex-1 flex-col border-r border-arena-border">
          {/* matrix header: trinket, HP / mana, available cooldowns, auras */}
          <div
            className="grid flex-shrink-0 border-b border-arena-border2 bg-arena-panel"
            style={{ gridTemplateColumns: cols }}
          >
            <div className="flex items-end justify-center pb-[7px] font-display text-[9px] tracking-[1px] text-arena-faint">
              TIME
            </div>
            {players.map((p) => (
              <PlayerHeader
                key={p.guid}
                p={p}
                spec={specDisplayName(p.class, p.spec)}
                state={snap?.players[p.name]}
                spells={spells}
                cooldowns={cooldownDisplay[p.name] ?? []}
                trinketOnCd={onCooldown(trinketUses[p.name] ?? [], tNow)}
                racialOnCd={onCooldown(racialUses[p.name] ?? [], tNow)}
                tNow={tNow}
              />
            ))}
          </div>

          {/* matrix body: per-second × player cast grid, with a tracking band */}
          <div ref={scrollRef} className="relative min-h-0 flex-1 overflow-auto">
            <div
              className="pointer-events-none absolute left-0 right-0 z-10 border-y border-arena-gold/50 bg-arena-gold/10"
              style={{ top: activeRow * ROW_H, height: ROW_H }}
            />
            <MatrixBody
              rows={rows}
              cols={cols}
              players={players}
              spells={spells}
              onSeek={seekTo}
            />
          </div>
        </div>

        <PositioningPanel
          players={players}
          snap={snap}
          snaps={snaps}
          idx={idx}
          bounds={bounds}
          tNow={tNow}
        />
      </div>
    </div>
  );
}

function PlayerHeader({
  p,
  spec,
  state,
  spells,
  cooldowns,
  trinketOnCd,
  racialOnCd,
  tNow,
}: {
  p: Player;
  spec: string | null;
  state: SnapshotPlayer | undefined;
  spells: SpellIndex;
  cooldowns: CooldownUse[];
  trinketOnCd: boolean;
  racialOnCd: boolean;
  tNow: number;
}) {
  const col = classColor(p.class);
  const racialName = p.race ? RACIAL_BY_RACE[p.race] : undefined;
  const racialRec = racialName ? spells.byName.get(racialName.toLowerCase()) : undefined;
  const hp = state?.hp ?? 0;
  const mana = state?.manaPct ?? 0;
  const alive = state?.alive ?? true;
  const tint =
    p.team === "friendly"
      ? "rgb(var(--arena-gold) / 0.04)"
      : "rgb(var(--arena-bad) / 0.04)";
  return (
    <div
      className="min-w-0 border-l border-arena-border px-2 pb-2 pt-[7px]"
      style={{ background: tint }}
    >
      <div className="flex items-start justify-between gap-1">
        <div className="min-w-0">
          <div
            className="flex items-center gap-1 truncate text-[12px] font-bold"
            style={{ color: col, opacity: alive ? 1 : 0.4 }}
          >
            {factionIcon(p.faction) && (
              <img
                src={factionIcon(p.faction) ?? undefined}
                alt={p.faction ?? ""}
                title={p.faction ?? undefined}
                className="h-[11px] w-[11px] flex-shrink-0 rounded-sm"
              />
            )}
            <span className="truncate">{p.name}</span>
          </div>
          <div className="truncate font-display text-[9px] text-arena-faint">
            {spec ? `${spec} ${p.class ?? "?"}` : p.class ?? "?"}
            {p.race && ` · ${p.race}`}
          </div>
        </div>
        <div className="flex flex-shrink-0 items-start gap-1">
          <SpellIcon
            rec={TRINKET_REC}
            name="PvP Trinket"
            size="small"
            px={20}
            ring={trinketOnCd ? undefined : "rgb(var(--arena-gold))"}
            dimmed={trinketOnCd}
            sub={trinketOnCd ? "On cooldown" : "Ready"}
          />
          {racialName && (
            <SpellIcon
              rec={racialRec}
              name={racialName}
              size="small"
              px={20}
              ring={racialOnCd ? undefined : "rgb(var(--arena-gold))"}
              dimmed={racialOnCd}
              sub={racialOnCd ? "On cooldown" : "Ready"}
            />
          )}
        </div>
      </div>

      {/* HP */}
      <div className="relative mb-[3px] mt-[6px] h-[11px] overflow-hidden rounded-[3px] border border-arena-border bg-arena-black">
        <div className="h-full" style={{ width: `${hp}%`, background: col }} />
        <span className="absolute right-1 top-0 font-display text-[8px] font-extrabold leading-[11px] text-black/60">
          {alive ? hp : "DEAD"}
        </span>
      </div>
      {/* resource (mana / rage / energy by power type) */}
      <div className="mb-[6px] h-[5px] overflow-hidden rounded-[3px] border border-arena-border bg-arena-black">
        <div
          className="h-full"
          style={{ width: `${mana}%`, background: powerColor(state?.powerType) }}
        />
      </div>

      {/* available cooldowns (darkened while on cooldown) */}
      {cooldowns.length > 0 && (
        <div className="mb-[5px] flex flex-wrap gap-1">
          {cooldowns.map((cd) => {
            const rec =
              (cd.spellId != null ? spells.byId.get(cd.spellId) : undefined) ??
              spells.byName.get(cd.spell.toLowerCase());
            const onCd = onCooldown(cd.uses, tNow);
            return (
              <SpellIcon
                key={cd.spell}
                rec={rec}
                name={cd.spell}
                size="small"
                px={18}
                dimmed={onCd}
                sub={onCd ? "On cooldown" : "Ready"}
              />
            );
          })}
        </div>
      )}

      {/* current auras — buffs and debuffs on separate rows */}
      <div className="flex min-h-[18px] flex-wrap gap-1 border-t border-arena-border/60 pt-[5px]">
        {(state?.buffs ?? []).map((b, i) => (
          <SpellIcon
            key={`b${i}`}
            rec={spells.byName.get(b.toLowerCase())}
            name={b}
            size="small"
            px={17}
            ring="rgb(var(--arena-good))"
            sub="Buff"
            stacks={state?.stacks?.[b]}
          />
        ))}
      </div>
      {(state?.debuffs ?? []).length > 0 && (
        <div className="flex min-h-[18px] flex-wrap gap-1 pt-[3px]">
          {(state?.debuffs ?? []).map((d, i) => (
            <SpellIcon
              key={`d${i}`}
              rec={spells.byName.get(d.toLowerCase())}
              name={d}
              size="small"
              px={17}
              ring="rgb(var(--arena-bad))"
              sub="Debuff"
              stacks={state?.stacks?.[d]}
            />
          ))}
        </div>
      )}
    </div>
  );
}

interface MatrixRow {
  t: number;
  byPlayer: Record<string, CastEvent[]>;
}

// Heavy and cursor-independent → memoized so playback ticks don't reconcile it.
const MatrixBody = memo(function MatrixBody({
  rows,
  cols,
  players,
  spells,
  onSeek,
}: {
  rows: MatrixRow[];
  cols: string;
  players: Player[];
  spells: SpellIndex;
  onSeek: (t: number) => void;
}) {
  return (
    <div>
      {rows.map((row) => (
        <div
          key={row.t}
          className="grid border-b border-arena-rowline"
          style={{ gridTemplateColumns: cols, minHeight: ROW_H }}
        >
          <button
            onClick={() => onSeek(row.t)}
            title={`Jump to ${clock(row.t)}`}
            className="flex items-center justify-center border-r border-arena-border font-display text-[10px] text-arena-faint hover:bg-arena-gold/10 hover:text-arena-gold"
          >
            {clock(row.t)}
          </button>
          {players.map((p) => {
            const tint =
              p.team === "friendly"
                ? "rgb(var(--arena-gold) / 0.025)"
                : "rgb(var(--arena-bad) / 0.025)";
            return (
              <div
                key={p.guid}
                className="flex items-center gap-1 overflow-hidden border-l border-arena-rowline px-[5px] py-[2px]"
                style={{ background: tint }}
              >
                {(row.byPlayer[p.name] ?? []).map((c, i) => {
                  const rec =
                    (c.spellId != null
                      ? spells.byId.get(c.spellId)
                      : undefined) ??
                    spells.byName.get(c.spell.toLowerCase());
                  const onTarget =
                    c.target && c.target !== c.player ? ` on ${c.target}` : "";
                  return (
                    <SpellIcon
                      key={i}
                      rec={rec}
                      name={c.spell}
                      size="medium"
                      px={22}
                      sub={`${c.clock} · cast${onTarget}`}
                    />
                  );
                })}
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
});

function buildMatrix(
  casts: CastEvent[],
  players: Player[],
  duration: number
): MatrixRow[] {
  const names = new Set(players.map((p) => p.name));
  const nRows = Math.floor(duration) + 1;
  const rows: MatrixRow[] = Array.from({ length: nRows }, (_, i) => ({
    t: i,
    byPlayer: {},
  }));
  for (const c of casts) {
    if (!names.has(c.player)) continue;
    const i = Math.min(nRows - 1, Math.floor(c.t));
    (rows[i].byPlayer[c.player] ??= []).push(c);
  }
  return rows;
}

interface CooldownUse {
  spell: string;
  spellId: number | null;
  uses: [number, number][]; // [usedAt, readyAt]
}

function buildCooldowns(events: ArenaEvent[]): Record<string, CooldownUse[]> {
  const byPlayer: Record<string, Map<string, CooldownUse>> = {};
  for (const e of events) {
    if (e.type !== "COOLDOWN_USED") continue;
    const player = typeof e.player === "string" ? e.player : undefined;
    const spell = typeof e.spell === "string" ? e.spell : undefined;
    if (!player || !spell) continue;
    const ready = typeof e.readyAt === "number" ? e.readyAt : e.t;
    const map = (byPlayer[player] ??= new Map());
    let cu = map.get(spell);
    if (!cu) {
      cu = { spell, spellId: e.spellId ?? null, uses: [] };
      map.set(spell, cu);
    }
    cu.uses.push([e.t, ready]);
  }
  return Object.fromEntries(
    Object.entries(byPlayer).map(([p, m]) => [p, [...m.values()]])
  );
}

/** Trinket-use cooldown windows per player (rare; usually none in a match). */
function buildTrinketUses(
  events: ArenaEvent[],
  casts: CastEvent[],
  spells: SpellIndex
): Record<string, [number, number][]> {
  const out: Record<string, [number, number][]> = {};
  const consider = (
    player: string | undefined,
    spellId: number | null | undefined,
    spell: string | undefined,
    t: number
  ) => {
    if (!player) return;
    const rec =
      (spellId != null ? spells.byId.get(spellId) : undefined) ??
      (spell ? spells.byName.get(spell.toLowerCase()) : undefined);
    if (rec?.trinket) (out[player] ??= []).push([t, t + (rec.cooldown ?? 120)]);
  };
  for (const e of events) {
    if (e.type === "COOLDOWN_USED")
      consider(
        typeof e.player === "string" ? e.player : undefined,
        e.spellId,
        e.spell,
        e.t
      );
  }
  for (const c of casts) consider(c.player, c.spellId, c.spell, c.t);
  return out;
}

/** Racial-ability cooldown windows per player, keyed by RACIAL_BY_RACE off
 * each player's ArenaAnalytics-derived race. Only scans castTimeline (not
 * arenaEvents' COOLDOWN_USED) since racials aren't in the class-cooldown
 * detection spells.json drives — a plain SPELL_CAST_SUCCESS is all a racial
 * cast ever produces. */
function buildRacialUses(
  casts: CastEvent[],
  players: Player[],
  spells: SpellIndex
): Record<string, [number, number][]> {
  const racialByPlayer = new Map<string, string>();
  for (const p of players) {
    const racial = p.race && RACIAL_BY_RACE[p.race];
    if (racial) racialByPlayer.set(p.name, racial);
  }
  if (racialByPlayer.size === 0) return {};

  const out: Record<string, [number, number][]> = {};
  for (const c of casts) {
    const racial = racialByPlayer.get(c.player);
    if (!racial || c.spell.toLowerCase() !== racial.toLowerCase()) continue;
    const cooldown = spells.byName.get(racial.toLowerCase())?.cooldown ?? 120;
    (out[c.player] ??= []).push([c.t, c.t + cooldown]);
  }
  return out;
}

function onCooldown(uses: [number, number][], t: number): boolean {
  return uses.some(([s, r]) => t >= s && t < r);
}

// --- positioning minimap ----------------------------------------------------

interface Bounds {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
}

function posBounds(snaps: StateSnapshot[]): Bounds {
  let minX = Infinity,
    maxX = -Infinity,
    minY = Infinity,
    maxY = -Infinity;
  for (const s of snaps) {
    for (const p of Object.values(s.players)) {
      const pos = p.pos;
      if (!pos || pos.length < 2 || (!pos[0] && !pos[1])) continue;
      minX = Math.min(minX, pos[0]);
      maxX = Math.max(maxX, pos[0]);
      minY = Math.min(minY, pos[1]);
      maxY = Math.max(maxY, pos[1]);
    }
  }
  if (!isFinite(minX)) return { minX: 0, maxX: 1, minY: 0, maxY: 1 };
  return { minX, maxX, minY, maxY };
}

// World coords -> 0..100 within the map box (8% margin). Y is inverted so the
// layout reads naturally; exact orientation gets calibrated to the real art.
function norm(pos: number[], b: Bounds): [number, number] {
  const M = 8;
  const span = 100 - 2 * M;
  const dx = b.maxX - b.minX || 1;
  const dy = b.maxY - b.minY || 1;
  return [
    M + ((pos[0] - b.minX) / dx) * span,
    M + ((b.maxY - pos[1]) / dy) * span,
  ];
}

function PositioningPanel({
  players,
  snap,
  snaps,
  idx,
  bounds,
  tNow,
}: {
  players: Player[];
  snap: StateSnapshot | undefined;
  snaps: StateSnapshot[];
  idx: number;
  bounds: Bounds;
  tNow: number;
}) {
  const [trails, setTrails] = useState<Set<string>>(new Set());
  const [hover, setHover] = useState<string | null>(null);

  const toggle = (name: string) =>
    setTrails((s) => {
      const next = new Set(s);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });

  // Trail = the player's path from t=0 up to the cursor (stops at death).
  const trailPaths = useMemo(() => {
    const out: { name: string; color: string; points: string }[] = [];
    for (const p of players) {
      if (!trails.has(p.name)) continue;
      const pts: string[] = [];
      for (let i = 0; i <= idx && i < snaps.length; i++) {
        const st = snaps[i].players[p.name];
        if (!st || !st.alive) break;
        if (!st.pos) continue;
        const [nx, ny] = norm(st.pos, bounds);
        pts.push(`${nx.toFixed(1)},${ny.toFixed(1)}`);
      }
      if (pts.length > 1)
        out.push({ name: p.name, color: classColor(p.class), points: pts.join(" ") });
    }
    return out;
  }, [players, trails, idx, snaps, bounds]);

  return (
    <div className="flex w-[320px] flex-shrink-0 flex-col gap-[11px] overflow-auto bg-arena-panel2 p-4">
      <div className="flex items-center justify-between">
        <span className="font-display text-[11px] tracking-[1.5px] text-arena-muted">
          POSITIONING
        </span>
        <span className="font-display text-[12px] text-arena-gold">
          {clock(tNow)}
        </span>
      </div>

      {/* map — background is a placeholder for the real arena art */}
      <div
        className="relative aspect-square w-full overflow-hidden rounded-xl border border-arena-border2"
        style={{
          background:
            "repeating-linear-gradient(45deg, rgb(var(--arena-panel2)), rgb(var(--arena-panel2)) 10px, rgb(var(--arena-black)) 10px, rgb(var(--arena-black)) 20px)",
        }}
      >
        <div className="absolute left-[10px] top-[8px] font-display text-[9px] tracking-[1px] text-arena-border2">
          ARENA MAP · art placeholder
        </div>

        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          className="absolute inset-0 h-full w-full"
          style={{ overflow: "visible" }}
        >
          {trailPaths.map((tp) => (
            <polyline
              key={tp.name}
              points={tp.points}
              fill="none"
              stroke={tp.color}
              strokeWidth={0.8}
              strokeOpacity={0.65}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
          ))}
        </svg>

        {players.map((p, i) => {
          const st = snap?.players[p.name];
          if (!st || !st.pos) return null;
          const dead = !st.alive;
          const [nx, ny] = norm(st.pos, bounds);
          const ring = dead
            ? "rgb(var(--arena-border2))"
            : p.team === "friendly"
              ? "rgb(var(--arena-gold))"
              : "rgb(var(--arena-bad))";
          return (
            <div
              key={p.guid}
              title={p.name}
              onMouseEnter={() => setHover(`${p.name} · ${p.class ?? "?"}`)}
              onMouseLeave={() => setHover(null)}
              className="absolute flex h-[23px] w-[23px] items-center justify-center rounded-full"
              style={{
                left: `${nx}%`,
                top: `${ny}%`,
                transform: "translate(-50%,-50%)",
                background: dead ? "rgb(var(--arena-raised))" : classColor(p.class),
                border: `2px solid ${ring}`,
                boxShadow: `0 0 9px ${ring}`,
                transition: "left .12s linear, top .12s linear",
                opacity: dead ? 0.5 : 1,
                zIndex: 3,
              }}
            >
              <span className="font-display text-[11px] font-extrabold text-arena-black">
                {i + 1}
              </span>
            </div>
          );
        })}
      </div>

      <div className="h-[16px] text-center font-display text-[12px] text-arena-gold">
        {hover ?? ""}
      </div>

      <div className="font-display text-[10px] tracking-[1px] text-arena-faint">
        LEGEND · click to toggle a trail
      </div>
      <div className="flex flex-col gap-[2px]">
        {players.map((p, i) => {
          const on = trails.has(p.name);
          return (
            <div
              key={p.guid}
              onClick={() => toggle(p.name)}
              className="flex cursor-pointer items-center gap-2 rounded-md px-[6px] py-[5px] text-[12px] hover:bg-arena-raised"
              style={{ opacity: on ? 1 : 0.55 }}
            >
              <span
                className="flex h-[18px] w-[18px] items-center justify-center rounded font-display text-[10px] font-extrabold text-[#000000]"
                style={{ background: classColor(p.class) }}
              >
                {i + 1}
              </span>
              <span className="font-semibold" style={{ color: classColor(p.class) }}>
                {p.name}
              </span>
              <span className="text-arena-faint">{p.class}</span>
              <span
                className="ml-auto font-display text-[10px]"
                style={{ color: on ? "rgb(var(--arena-gold))" : "rgb(var(--arena-faint))" }}
              >
                {on ? "● trail" : "○"}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// A handful of high-signal event types become scrubber ticks.
function keyTicks(events: ArenaEvent[], duration: number) {
  const colorFor: Record<string, string> = {
    DEATH: "rgb(var(--arena-bad))",
    KILL_WINDOW: "rgb(var(--arena-warn))",
    COOLDOWN_USED: "rgb(var(--arena-gold))",
  };
  return events
    .filter((e) => e.type in colorFor)
    .map((e) => ({
      t: e.t,
      left: duration > 0 ? (e.t / duration) * 100 : 0,
      color: colorFor[e.type],
      title: `${e.clock} ${e.type}${e.player ? " · " + e.player : ""}`,
    }));
}
