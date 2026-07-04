import { Link, useNavigate, useParams } from "react-router-dom";
import { useMatch } from "../api/hooks";
import { ErrorNote, Spinner } from "../components/ui";
import { clock, matchDate, outcomeBadge } from "../lib/wow";
import Overview from "./tabs/Overview";
import Replay from "./tabs/Replay";
import MistakesTab from "./tabs/Mistakes";
import Coaching from "./tabs/Coaching";
import type { ArfDocument } from "../api/types";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "replay", label: "Replay" },
  { id: "mistakes", label: "Mistakes" },
  { id: "ai", label: "AI Coaching" },
];

export default function MatchDetail() {
  const { id, tab = "overview" } = useParams();
  const navigate = useNavigate();
  const { data: doc, isLoading, error } = useMatch(id);

  if (isLoading) return <Spinner label="Loading match…" />;
  if (error) return <ErrorNote error={error} />;
  if (!doc) return null;

  const m = doc.metadata;
  const badge = outcomeBadge(m.winner);

  return (
    <div className="flex h-screen flex-col overflow-hidden">
      {/* match header */}
      <div className="flex flex-shrink-0 items-center gap-[18px] border-b border-arena-border bg-arena-panel2 px-7 py-[15px]">
        <Link
          to="/matches"
          className="flex items-center gap-[6px] text-[13px] text-arena-muted hover:text-arena-dim"
        >
          ‹ Matches
        </Link>
        <div className="h-[26px] w-px bg-arena-border2" />
        <div
          className="rounded-md px-[11px] py-[3px] font-display text-[13px] font-extrabold"
          style={{ background: badge.background, color: badge.color }}
        >
          {badge.label}
        </div>
        <div>
          <div className="text-[17px] font-bold">
            {m.friendlyComp}{" "}
            <span className="text-[14px] font-normal text-arena-faint">vs</span>{" "}
            {m.enemyComp}
          </div>
          <div className="font-display text-[11px] text-arena-muted">
            {matchDate(m.date, m.time)} · {m.bracket} · {m.map} ·{" "}
            {clock(m.duration)}
          </div>
        </div>
      </div>

      {/* tabs */}
      <div className="flex flex-shrink-0 gap-1 border-b border-arena-border bg-arena-panel2 px-7">
        {TABS.map((t) => {
          const active = t.id === tab;
          return (
            <button
              key={t.id}
              onClick={() => navigate(`/matches/${id}/${t.id}`)}
              className="-mb-px flex items-center gap-[7px] border-b-2 px-4 py-3 text-[13px] font-semibold"
              style={{
                color: active ? "#ece2cf" : "#7a6647",
                borderColor: active ? "#d9b15a" : "transparent",
              }}
            >
              {t.label}
              {t.id === "mistakes" && doc.mistakes.length > 0 && (
                <span className="rounded-full bg-arena-bad/15 px-[6px] py-px font-display text-[10px] text-arena-bad">
                  {doc.mistakes.length}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <TabBody tab={tab} id={id!} doc={doc} />
    </div>
  );
}

function TabBody({
  tab,
  id,
  doc,
}: {
  tab: string;
  id: string;
  doc: ArfDocument;
}) {
  switch (tab) {
    case "replay":
      return <Replay id={id} />;
    case "mistakes":
      return <MistakesTab id={id} />;
    case "ai":
      return <Coaching id={id} />;
    default:
      return <Overview doc={doc} />;
  }
}
