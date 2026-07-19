import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useGuides, useMatch, useUpdateAnnotation } from "../api/hooks";
import { ErrorNote, Spinner } from "../components/ui";
import { findMatchGuide } from "../lib/guides";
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
  const [notesOpen, setNotesOpen] = useState(false);
  const annotate = useUpdateAnnotation(id);
  const { data: guides } = useGuides();

  if (isLoading) return <Spinner label="Loading match…" />;
  if (error) return <ErrorNote error={error} />;
  if (!doc) return null;

  const m = doc.metadata;
  const badge = outcomeBadge(m.winner);
  const ann = doc.annotation;
  const guide = findMatchGuide(guides, m.bracket, m.friendlyComp, m.enemyComp);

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
          title={badge.title}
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
            {m.matchType && (
              <>
                {" · "}
                <span className="text-arena-gold">
                  {m.matchType === "rated"
                    ? `Rated ${m.rating ?? "?"}${
                        m.ratingDelta != null
                          ? ` (${m.ratingDelta >= 0 ? "+" : ""}${m.ratingDelta})`
                          : ""
                      }`
                    : m.matchType[0].toUpperCase() + m.matchType.slice(1)}
                </span>
                {m.mmr != null && (
                  <span> · MMR {m.mmr}{m.enemyMmr != null ? ` vs ${m.enemyMmr}` : ""}</span>
                )}
              </>
            )}
          </div>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <a
            href={guide ? `/brain/matchups/${guide.id}` : undefined}
            target="_blank"
            rel="noopener noreferrer"
            onClick={(e) => {
              if (!guide) e.preventDefault();
            }}
            aria-disabled={!guide}
            title={guide ? "Open matchup guide" : "No matchup guide for this comp"}
            className={`flex items-center gap-[6px] rounded-md border px-[11px] py-[7px] text-[12px] font-semibold transition ${
              guide
                ? "cursor-pointer text-arena-dim hover:text-arena-gold"
                : "pointer-events-none cursor-not-allowed opacity-40 text-arena-dim"
            }`}
            style={{ background: "rgb(var(--arena-raised))", borderColor: "rgb(var(--arena-border))" }}
          >
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z" />
              <path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z" />
            </svg>
            Open Guide
          </a>
          <button
            onClick={() => annotate.mutate({ flagged: !ann.flagged })}
            disabled={annotate.isPending}
            title={ann.flagged ? "Unflag for review" : "Flag for review"}
            className="flex items-center gap-[6px] rounded-md border px-[11px] py-[7px] text-[12px] font-semibold transition disabled:opacity-60"
            style={{
              background: ann.flagged ? "rgb(var(--arena-gold) / 0.12)" : "rgb(var(--arena-raised))",
              borderColor: ann.flagged ? "rgb(var(--arena-gold) / 0.35)" : "rgb(var(--arena-border))",
              color: ann.flagged ? "rgb(var(--arena-gold))" : "rgb(var(--arena-muted))",
            }}
          >
            <svg
              width="13"
              height="13"
              viewBox="0 0 24 24"
              fill={ann.flagged ? "currentColor" : "none"}
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
            </svg>
            {ann.flagged ? "Flagged" : "Flag for review"}
          </button>
          <button
            onClick={() => setNotesOpen((v) => !v)}
            className="flex items-center gap-[6px] rounded-md border px-[11px] py-[7px] text-[12px] font-semibold text-arena-dim transition"
            style={{
              background: notesOpen ? "rgb(var(--arena-gold) / 0.12)" : "rgb(var(--arena-raised))",
              borderColor: notesOpen ? "rgb(var(--arena-gold) / 0.35)" : "rgb(var(--arena-border))",
            }}
          >
            Notes{ann.notes && !notesOpen ? " •" : ""}
          </button>
        </div>
      </div>

      {notesOpen && <NotesPanel id={id!} notes={ann.notes} />}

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
                color: active ? "rgb(var(--arena-text))" : "rgb(var(--arena-faint))",
                borderColor: active ? "rgb(var(--arena-gold))" : "transparent",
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

/** Free-text coaching notes for a match — saves on blur, only when changed. */
function NotesPanel({ id, notes }: { id: string; notes: string }) {
  const annotate = useUpdateAnnotation(id);
  const [draft, setDraft] = useState(notes);

  return (
    <div className="flex-shrink-0 border-b border-arena-border bg-arena-panel2 px-7 py-3">
      <textarea
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={() => {
          if (draft !== notes) annotate.mutate({ notes: draft });
        }}
        placeholder="What went wrong or well in this match…"
        rows={3}
        className="w-full resize-y rounded-lg border border-arena-border bg-arena-raised px-3 py-2 text-[13px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
      />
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
      return (
        <Coaching
          id={id}
          friendlyComp={doc.metadata.friendlyComp}
          enemyComp={doc.metadata.enemyComp}
        />
      );
    default:
      return <Overview doc={doc} />;
  }
}
