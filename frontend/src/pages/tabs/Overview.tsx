import { useNavigate, useParams } from "react-router-dom";
import type { ArfDocument, Player } from "../../api/types";
import { Panel } from "../../components/ui";
import { classColor, clock, factionIcon, ironforgeUrl, severityColor } from "../../lib/wow";

type Tally = Record<string, number>;

function ScoreRow({
  p,
  dmg,
  heal,
  dmgMax,
  healMax,
  showLeft,
}: {
  p: Player;
  dmg: number;
  heal: number;
  dmgMax: number;
  healMax: number;
  showLeft: boolean;
}) {
  const profileUrl = ironforgeUrl(p.name, p.server);
  return (
    <div className="grid grid-cols-[1.3fr_1fr_1fr] items-center gap-[10px] border-b border-arena-rowline px-[18px] py-[9px]">
      <div className="min-w-0">
        <div
          className="flex items-center gap-[5px] truncate text-[13px] font-bold"
          style={{ color: classColor(p.class) }}
        >
          {factionIcon(p.faction) && (
            <img
              src={factionIcon(p.faction) ?? undefined}
              alt={p.faction ?? ""}
              title={p.faction ?? undefined}
              className="h-[12px] w-[12px] flex-shrink-0 rounded-sm"
            />
          )}
          {profileUrl ? (
            <a
              href={profileUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="hover:underline"
              title={`Open ${p.name} on ironforge.pro`}
            >
              {p.name}
            </a>
          ) : (
            p.name
          )}
          {p.server && (
            <span className="ml-1 text-[11px] font-normal text-arena-faint">
              -{p.server}
            </span>
          )}
        </div>
        <div className="font-display text-[10px] text-arena-faint">
          {p.class ?? "?"}
          {p.race && ` · ${p.race}`}
          {p.diedAt != null ? (
            <span className="text-arena-bad"> · died {clock(p.diedAt)}</span>
          ) : (
            showLeft &&
            p.leftAt != null && (
              <span className="text-arena-gold"> · left {clock(p.leftAt)}</span>
            )
          )}
        </div>
      </div>
      <Bar value={dmg} max={dmgMax} color="#C77DFF" label={`${dmg.toLocaleString()} dmg`} />
      <Bar value={heal} max={healMax} color="#6fae4f" label={`${heal.toLocaleString()} heal`} />
    </div>
  );
}

function Bar({
  value,
  max,
  color,
  label,
}: {
  value: number;
  max: number;
  color: string;
  label: string;
}) {
  const pct = max > 0 ? Math.round((value / max) * 100) : 0;
  return (
    <div>
      <div className="h-[6px] overflow-hidden rounded-[3px] bg-arena-black">
        <div className="h-full" style={{ width: `${pct}%`, background: color }} />
      </div>
      <div className="mt-[2px] font-display text-[10px] text-arena-muted">
        {label}
      </div>
    </div>
  );
}

export default function Overview({ doc }: { doc: ArfDocument }) {
  const navigate = useNavigate();
  const { id } = useParams();
  const dmg = (doc.statistics.damageDone ?? {}) as Tally;
  const heal = (doc.statistics.effectiveHealing ?? {}) as Tally;
  const dmgMax = Math.max(1, ...Object.values(dmg));
  const healMax = Math.max(1, ...Object.values(heal));

  const friendly = doc.metadata.players.filter((p) => p.team === "friendly");
  const enemy = doc.metadata.players.filter((p) => p.team === "enemy");
  const winner = doc.metadata.winner;
  const showLeftFriendly = winner === "Unknown" || winner === "Enemy";
  const showLeftEnemy = winner === "Unknown" || winner === "Friendly";
  const topMistakes = [...doc.mistakes]
    .sort((a, b) => b.confidence - a.confidence)
    .slice(0, 3);

  return (
    <div className="min-h-0 flex-1 overflow-auto px-7 py-6">
      <div className="grid grid-cols-1 gap-[18px] lg:grid-cols-[1.55fr_1fr]">
        <Panel className="overflow-hidden">
          <div className="border-b border-arena-border px-[18px] py-[13px] text-[14px] font-semibold">
            Scoreboard
          </div>
          <div className="px-[18px] pb-1 pt-[6px] font-display text-[10px] tracking-[1px] text-arena-gold">
            YOUR TEAM · {doc.metadata.friendlyComp}
          </div>
          {friendly.map((p) => (
            <ScoreRow
              key={p.guid}
              p={p}
              dmg={dmg[p.name] ?? 0}
              heal={heal[p.name] ?? 0}
              dmgMax={dmgMax}
              healMax={healMax}
              showLeft={showLeftFriendly}
            />
          ))}
          <div className="px-[18px] pb-1 pt-2 font-display text-[10px] tracking-[1px] text-arena-bad">
            ENEMY · {doc.metadata.enemyComp}
          </div>
          {enemy.map((p) => (
            <ScoreRow
              key={p.guid}
              p={p}
              dmg={dmg[p.name] ?? 0}
              heal={heal[p.name] ?? 0}
              dmgMax={dmgMax}
              healMax={healMax}
              showLeft={showLeftEnemy}
            />
          ))}
        </Panel>

        <div className="flex flex-col gap-4">
          <div
            className="rounded-xl border p-[18px]"
            style={{
              borderColor: "rgb(var(--arena-gold) / 0.35)",
              background:
                "linear-gradient(150deg, rgb(var(--arena-raised)), rgb(var(--arena-panel)))",
            }}
          >
            <div className="mb-2 flex items-center gap-2">
              <span className="h-[7px] w-[7px] rounded-full bg-arena-gold shadow-[0_0_8px_rgb(var(--arena-gold))]" />
              <span className="font-display text-[11px] tracking-[1px] text-arena-gold">
                AI COACH
              </span>
            </div>
            <div className="mb-[14px] text-[15px] font-semibold leading-[1.4]">
              {doc.mistakes.length} issues flagged across{" "}
              {clock(doc.metadata.duration)} of play. Open the coaching report
              for the breakdown.
            </div>
            <button
              onClick={() => navigate(`/matches/${id}/ai`)}
              className="inline-flex items-center gap-[6px] rounded-lg bg-arena-gold px-[14px] py-2 text-[13px] font-bold text-[#000000]"
            >
              Open AI Coaching →
            </button>
          </div>

          <Panel className="p-4">
            <div className="mb-[10px] flex items-center justify-between">
              <span className="text-[14px] font-semibold">Top issues</span>
            </div>
            {topMistakes.map((mi, i) => (
              <div
                key={i}
                className="flex items-start gap-[10px] border-t border-arena-rowline py-2"
              >
                <span
                  className="mt-px flex-shrink-0 font-display text-[11px]"
                  style={{ color: severityColor(mi.severity) }}
                >
                  {mi.clock}
                </span>
                <span className="text-[12.5px] leading-[1.35] text-arena-dim">
                  {mi.title}
                </span>
              </div>
            ))}
            {topMistakes.length === 0 && (
              <div className="py-3 text-[13px] text-arena-muted">
                No mistakes flagged — clean game.
              </div>
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}
