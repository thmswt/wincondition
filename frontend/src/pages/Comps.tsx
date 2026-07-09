import { useComps } from "../api/hooks";
import type { CompTierEntry } from "../api/types";
import { ClassGlyph, ErrorNote, PageHeader, Panel, Spinner } from "../components/ui";
import { useMockLogin } from "../lib/mockAuth";

// Reference library of arena comps: db/files/tier_lists/*.md (default per-bracket lists;
// a class-specific list is used instead once logged in, if one exists for that
// class - see backend/app/comps.py). Win/loss rollups only appear once logged
// in and only cover matches where the detected player is on the friendly side.
// Login itself is toggled from the sidebar identity, not here.
export default function Comps() {
  const { player, loggedIn } = useMockLogin();

  return (
    <div className="h-screen overflow-auto px-8 py-6">
      <PageHeader
        title="Comps"
        subtitle="Reference tier lists for TBC arena — log in (bottom of the sidebar) to see your own class list and win/loss record."
      />
      <BracketSection bracket="2v2" player={loggedIn ? player : null} />
      <BracketSection bracket="3v3" player={loggedIn ? player : null} />
    </div>
  );
}

function BracketSection({
  bracket,
  player,
}: {
  bracket: string;
  player: string | null;
}) {
  const { data, isLoading, error } = useComps(bracket, player);

  return (
    <div className="mb-8">
      <div className="mb-3 flex items-center gap-3">
        <div className="font-display text-[13px] tracking-[1.5px] text-arena-gold">
          {bracket.toUpperCase()}
        </div>
        {data?.playerFound && (
          <div className="rounded-md border border-arena-border2 px-2 py-[2px] text-[11px] text-arena-faint">
            {data.scope === "default" ? "Default list" : `${data.scope} list`}
          </div>
        )}
      </div>
      {player && data && !data.playerFound && (
        <div className="mb-3 text-[12px] text-arena-faint">
          No analyzed matches found for "{player}" yet — showing the default
          list.
        </div>
      )}
      {isLoading && <Spinner />}
      {error && <ErrorNote error={error} />}
      {data && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {data.entries.map((e, i) => (
            <CompCard key={`${e.comp}-${i}`} entry={e} />
          ))}
        </div>
      )}
    </div>
  );
}

function tierBadgeClass(tier: string): string {
  switch (tier) {
    case "S":
      return "border-arena-gold text-arena-gold";
    case "A":
      return "border-arena-good text-arena-good";
    case "B":
      return "border-arena-tierB text-arena-tierB";
    default:
      return "border-arena-muted text-arena-muted";
  }
}

function CompCard({ entry }: { entry: CompTierEntry }) {
  const hasRecord = entry.wins !== undefined && entry.losses !== undefined;
  const total = hasRecord ? entry.wins! + entry.losses! : 0;
  const wr = hasRecord && total > 0 ? Math.round((entry.wins! / total) * 100) : null;

  return (
    <Panel className="p-[18px]">
      <div className="mb-[11px] flex items-center gap-[10px]">
        <span className="flex gap-[3px]">
          {entry.classes.map((cls, i) => (
            <ClassGlyph key={i} cls={cls} size={23} />
          ))}
        </span>
        <div className="min-w-0 flex-1">
          <div className="text-[16px] font-extrabold">{entry.nickname || entry.comp}</div>
          <div className="truncate text-[11px] text-arena-muted">
            {entry.specLabel}
          </div>
        </div>
        <span
          className={`flex h-[27px] w-[27px] flex-shrink-0 items-center justify-center rounded-[7px] border font-display text-[14px] font-extrabold ${tierBadgeClass(entry.tier)}`}
        >
          {entry.tier}
        </span>
      </div>
      {entry.tags.length > 0 && (
        <div className="mb-[11px] flex flex-wrap gap-[7px]">
          {entry.tags.map((tag) => (
            <span
              key={tag}
              className="rounded-[5px] border border-arena-border bg-arena-raised px-2 py-[3px] text-[10px] tracking-[0.5px] text-arena-dim"
            >
              {tag}
            </span>
          ))}
        </div>
      )}
      {entry.description && (
        <div className="mb-[13px] text-[12.5px] leading-[1.5] text-arena-dim">
          {entry.description}
        </div>
      )}
      {wr !== null ? (
        <div className="flex items-center gap-[10px]">
          <div className="h-[6px] flex-1 overflow-hidden rounded-[3px] bg-arena-black">
            <div className="h-full bg-arena-good" style={{ width: `${wr}%` }} />
          </div>
          <span className="font-display text-[12px] text-arena-dim">
            {wr}% · {entry.wins}W {entry.losses}L
          </span>
        </div>
      ) : (
        <div className="text-[12px] text-arena-faint">
          {hasRecord ? "No games recorded yet" : "Log in to see your record"}
        </div>
      )}
    </Panel>
  );
}
