import { useNavigate } from "react-router-dom";
import {
  useArenaPrinciples,
  useClassGuides,
  useGuides,
  useMistakeTaxonomy,
} from "../api/hooks";
import { PageHeader } from "../components/ui";

// Mirrors frontend_mockup/ArenaMind.dc.html's Brain section. "Matchup Guides",
// "Class & Talent Guides", "Arena Principles" and "Common Mistakes" are
// backed by real data (matchup_guides table / db/files/guides /
// db/files/principles / db/files/mistakes Markdown); the rest have no data
// model yet, so they're shown as present-but-disabled rather than faked with
// mock content.
interface Category {
  key: string;
  icon: string;
  title: string;
  desc: string;
  to?: string;
}

const CATEGORIES: Category[] = [
  {
    key: "matchups",
    icon: "⚔",
    title: "Matchup Guides",
    desc: "How to play into every common comp.",
    to: "/brain/matchups",
  },
  {
    key: "principles",
    icon: "◎",
    title: "Arena Principles",
    desc: "Core concepts that apply every game.",
    to: "/brain/principles",
  },
  {
    key: "classes",
    icon: "❖",
    title: "Class & Talent Guides",
    desc: "Spec-by-spec PvP play.",
    to: "/brain/classes",
  },
  {
    key: "playbooks",
    icon: "▦",
    title: "Comp Playbooks",
    desc: "Openers, win conditions, CC routes.",
  },
  {
    key: "mistakes",
    icon: "⚠",
    title: "Common Mistakes",
    desc: "Patterns the coach flags most.",
    to: "/brain/mistakes",
  },
];

function CategoryCard({ cat, count }: { cat: Category; count?: number }) {
  const navigate = useNavigate();
  const enabled = !!cat.to;

  return (
    <div
      onClick={enabled ? () => navigate(cat.to!) : undefined}
      className={`rounded-xl border border-arena-border bg-arena-panel p-[18px] ${
        enabled ? "cursor-pointer hover:bg-arena-raised" : "opacity-60"
      }`}
    >
      <div className="mb-[10px] flex items-center gap-3">
        <div className="flex h-[38px] w-[38px] flex-shrink-0 items-center justify-center rounded-[9px] border border-arena-gold/25 bg-arena-gold/10 text-[17px] text-arena-gold">
          {cat.icon}
        </div>
        <div className="min-w-0 flex-1">
          <div className="font-bold">{cat.title}</div>
          <div className="text-[12px] text-arena-muted">{cat.desc}</div>
        </div>
        {enabled ? (
          count !== undefined && (
            <div className="rounded-md border border-arena-border2 px-2 py-[3px] font-display text-[11px] text-arena-faint">
              {count}
            </div>
          )
        ) : (
          <div className="rounded-md border border-arena-border2 px-2 py-[3px] text-[11px] text-arena-faint">
            Coming soon
          </div>
        )}
      </div>
      {enabled && (
        <div className="mt-2 text-[12px] text-arena-gold">View all →</div>
      )}
    </div>
  );
}

export default function BrainHome() {
  const { data } = useGuides();
  const { data: classGuides } = useClassGuides();
  const { data: principles } = useArenaPrinciples();
  const { data: mistakes } = useMistakeTaxonomy();

  const countFor = (key: string): number | undefined => {
    if (key === "matchups") return data?.length;
    if (key === "classes")
      return classGuides?.reduce((n, c) => n + c.specs.length, 0);
    if (key === "principles") return principles?.principles.length;
    if (key === "mistakes")
      return mistakes?.categories.reduce((n, c) => n + c.mistakes.length, 0);
    return undefined;
  };

  return (
    <div className="h-screen overflow-auto px-7 py-6">
      <PageHeader
        title="Brain"
        subtitle="Your coaching knowledge base — feeds the AI coach as retrieval context."
      />
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {CATEGORIES.map((cat) => (
          <CategoryCard key={cat.key} cat={cat} count={countFor(cat.key)} />
        ))}
      </div>
    </div>
  );
}
