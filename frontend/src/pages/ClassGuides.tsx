import { Link, useNavigate, useParams } from "react-router-dom";
import { useClassGuide, useClassGuides, useSpells } from "../api/hooks";
import type {
  ClassGuide,
  ClassGuideBracket,
  ClassGuideBullet,
  ClassGuideSummary,
} from "../api/types";
import { SpellIcon, TooltipProvider } from "../components/SpellTooltip";
import { ClassGlyph, ErrorNote, Panel, PageHeader, Spinner } from "../components/ui";
import { iconUrl } from "../lib/icons";
import { specIcon } from "../lib/specs";
import { classColor } from "../lib/wow";

const TIER_COLOR: Record<string, string> = {
  S: "#c0392b",
  A: "#d8b24a",
  B: "#6fae4f",
  C: "#69ccf0",
  D: "#ad9670",
};

function titleCase(s: string): string {
  return s.charAt(0) + s.slice(1).toLowerCase();
}

export default function ClassGuides() {
  const { cls, spec } = useParams();
  const navigate = useNavigate();
  const { data: classes, isLoading, error } = useClassGuides();

  return (
    <div className="h-screen overflow-auto px-7 py-6">
      <Link
        to="/brain"
        className="mb-2 flex items-center gap-[6px] text-[13px] text-arena-muted hover:text-arena-dim"
      >
        ‹ Brain
      </Link>
      <PageHeader
        title="Class & Talent Guides"
        subtitle="Spec-by-spec PvP notes for TBC Classic arena."
      />

      {isLoading && <Spinner />}
      {error && <ErrorNote error={error} />}

      {classes && (
        <ClassPicker
          classes={classes}
          activeClass={cls}
          onPick={(c) => {
            const first = classes.find((x) => x.class === c)?.specs[0]?.spec;
            navigate(first ? `/brain/classes/${c}/${first}` : `/brain/classes/${c}`);
          }}
        />
      )}

      {classes && cls && (
        <SpecPicker
          cls={cls}
          specs={classes.find((c) => c.class === cls)?.specs ?? []}
          activeSpec={spec}
          onPick={(s) => navigate(`/brain/classes/${cls}/${s}`)}
        />
      )}

      {cls && spec && <GuideBody cls={cls} spec={spec} />}

      {classes && !cls && (
        <div className="mt-10 text-center text-[13px] text-arena-muted">
          Pick a class above to see its PvP guide.
        </div>
      )}
    </div>
  );
}

function ClassPicker({
  classes,
  activeClass,
  onPick,
}: {
  classes: ClassGuideSummary[];
  activeClass: string | undefined;
  onPick: (cls: string) => void;
}) {
  return (
    <div className="mb-5">
      <div className="mb-2 font-display text-[10px] tracking-[1.5px] text-arena-faint">
        1 · SELECT A CLASS
      </div>
      <div className="flex flex-wrap gap-[7px]">
        {classes.map((c) => {
          const active = c.class === activeClass;
          const color = classColor(c.class);
          return (
            <button
              key={c.class}
              onClick={() => onPick(c.class)}
              className="flex items-center gap-[8px] rounded-[9px] border px-[12px] py-[9px]"
              style={{
                background: active ? `${color}1f` : "rgb(var(--arena-panel))",
                borderColor: active ? `${color}80` : "rgb(var(--arena-gold) / 0.16)",
              }}
            >
              <ClassGlyph cls={c.class} size={22} />
              <span
                className="text-[13px] font-semibold"
                style={{ color: active ? color : "rgb(var(--arena-dim))" }}
              >
                {titleCase(c.class)}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function SpecPicker({
  cls,
  specs,
  activeSpec,
  onPick,
}: {
  cls: string;
  specs: Array<{ spec: string; title: string }>;
  activeSpec: string | undefined;
  onPick: (spec: string) => void;
}) {
  return (
    <div className="mb-6">
      <div className="mb-2 font-display text-[10px] tracking-[1.5px] text-arena-faint">
        2 · SELECT A SPEC
      </div>
      <div className="flex flex-wrap gap-[7px]">
        {specs.map((s) => {
          const active = s.spec === activeSpec;
          const icon = specIcon(cls, s.spec);
          return (
            <button
              key={s.spec}
              onClick={() => onPick(s.spec)}
              className="flex items-center gap-[7px] rounded-[7px] border px-[13px] py-[7px] text-[13px] font-semibold"
              style={{
                background: active ? "rgb(var(--arena-gold) / 0.14)" : "rgb(var(--arena-panel))",
                borderColor: active ? "rgb(var(--arena-gold) / 0.4)" : "rgb(var(--arena-gold) / 0.16)",
                color: active ? "rgb(var(--arena-gold))" : "rgb(var(--arena-muted))",
              }}
            >
              {icon && (
                <img
                  src={iconUrl(icon, "small")}
                  alt=""
                  className="h-[16px] w-[16px] rounded-[3px]"
                />
              )}
              {s.spec}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function GuideBody({ cls, spec }: { cls: string; spec: string }) {
  const { data: guide, isLoading, error } = useClassGuide(cls, spec);
  if (isLoading) return <Spinner label="Loading guide…" />;
  if (error) return <ErrorNote error={error} />;
  if (!guide) return null;

  const color = classColor(guide.class);

  return (
    <div className="flex flex-col gap-5">
      <div>
        <div
          className="font-display text-[20px] font-bold"
          style={{ color: "rgb(var(--arena-text))" }}
        >
          {guide.title}
        </div>
        {guide.sourceUrl && (
          <a
            href={guide.sourceUrl}
            target="_blank"
            rel="noreferrer"
            className="text-[12px] text-arena-muted hover:text-arena-dim"
          >
            Source ↗
          </a>
        )}
      </div>

      <MetaPosition guide={guide} color={color} />

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <BulletCard title="Strengths" items={guide.strengths} accent="rgb(var(--arena-good))" />
        <BulletCard title="Weaknesses" items={guide.weaknesses} accent="rgb(var(--arena-bad))" />
      </div>

      <CoreAbilities guide={guide} />

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <StatPriority guide={guide} />
        <BulletCard title="Race Choice" items={guide.raceChoice} accent="rgb(var(--arena-gold))" />
      </div>

      <BestComps tierList={guide.tierList} />

      <Panel className="p-4">
        <div className="mb-1 font-display text-[10px] tracking-[1.5px] text-arena-faint">
          {guide.furtherReading.heading.toUpperCase()}
        </div>
        <div className="text-[13px] leading-relaxed text-arena-dim">
          {guide.furtherReading.text}
        </div>
      </Panel>
    </div>
  );
}

function MetaPosition({ guide, color }: { guide: ClassGuide; color: string }) {
  return (
    <Panel className="p-4">
      <div className="mb-3 flex flex-wrap gap-[8px]">
        {guide.metaPosition.facts.map((f) => (
          <div
            key={f.label}
            className="rounded-[7px] border px-[11px] py-[7px]"
            style={{ borderColor: "rgb(var(--arena-gold) / 0.2)", background: "rgb(var(--arena-panel))" }}
          >
            <div className="font-display text-[9px] tracking-[1px] text-arena-faint">
              {f.label.toUpperCase()}
            </div>
            <div className="text-[13px] font-bold" style={{ color }}>
              {f.value}
            </div>
          </div>
        ))}
      </div>
      <div className="text-[13px] leading-relaxed text-arena-dim">
        {guide.metaPosition.summary}
      </div>
    </Panel>
  );
}

function BulletCard({
  title,
  items,
  accent,
}: {
  title: string;
  items: ClassGuideBullet[];
  accent: string;
}) {
  return (
    <Panel className="p-4">
      <div
        className="mb-3 font-display text-[10px] tracking-[1.5px]"
        style={{ color: accent }}
      >
        {title.toUpperCase()}
      </div>
      <div className="flex flex-col gap-[10px]">
        {items.map((it, i) => (
          <div key={i} className="text-[13px] leading-relaxed text-arena-dim">
            {it.lead && (
              <span className="font-bold text-arena-text">{it.lead}</span>
            )}
            {it.lead && it.detail ? " — " : ""}
            {it.detail}
          </div>
        ))}
      </div>
    </Panel>
  );
}

function StatPriority({ guide }: { guide: ClassGuide }) {
  return (
    <Panel className="p-4">
      <div className="mb-3 font-display text-[10px] tracking-[1.5px] text-arena-faint">
        STAT PRIORITY
      </div>
      <div className="mb-3 rounded-[7px] border border-arena-gold/30 bg-arena-gold/10 px-3 py-[9px] font-display text-[13px] text-arena-gold">
        {guide.statPriority.priority}
      </div>
      <div className="flex flex-col gap-[8px]">
        {guide.statPriority.notes.map((n, i) => (
          <div key={i} className="text-[13px] leading-relaxed text-arena-dim">
            {n.lead && (
              <span className="font-bold text-arena-text">{n.lead}</span>
            )}
            {n.lead && n.detail ? " — " : ""}
            {n.detail}
          </div>
        ))}
      </div>
    </Panel>
  );
}

function CoreAbilities({ guide }: { guide: ClassGuide }) {
  const spells = useSpells();
  return (
    <Panel className="p-4">
      <div className="mb-3 font-display text-[10px] tracking-[1.5px] text-arena-faint">
        CORE ABILITIES
      </div>
      <TooltipProvider>
        <div className="flex flex-col gap-[14px]">
          {guide.abilities.map((group) => (
            <div key={group.category}>
              <div className="mb-[8px] text-[12px] font-bold text-arena-dim">
                {group.category}
              </div>
              <div className="flex flex-wrap gap-[10px]">
                {group.abilities.map((name) => (
                  <div key={name} className="flex flex-col items-center gap-1 w-[64px]">
                    <SpellIcon
                      rec={spells.data?.byName.get(name.toLowerCase())}
                      name={name}
                      size="medium"
                      px={36}
                    />
                    <span className="text-center text-[10px] leading-tight text-arena-muted">
                      {name}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </TooltipProvider>
    </Panel>
  );
}

function BestComps({ tierList }: { tierList: ClassGuideBracket[] }) {
  return (
    <Panel className="p-4">
      <div className="mb-3 font-display text-[10px] tracking-[1.5px] text-arena-faint">
        BEST ARENA COMPOSITIONS
      </div>
      <div className="flex flex-col gap-4">
        {tierList.map((b) => (
          <div key={b.bracket}>
            <div className="mb-[8px] font-display text-[12px] font-bold text-arena-gold">
              {b.bracket}
            </div>
            <div className="flex flex-col gap-[8px]">
              {b.tiers.map((t) => (
                <div key={t.tier} className="flex items-start gap-[10px]">
                  <span
                    className="flex h-[22px] w-[22px] flex-shrink-0 items-center justify-center rounded-[6px] font-display text-[12px] font-extrabold text-[#1c1206]"
                    style={{ background: TIER_COLOR[t.tier] ?? "#ad9670" }}
                  >
                    {t.tier}
                  </span>
                  <div className="flex flex-wrap gap-[6px] pt-[2px]">
                    {t.comps.map((c) => (
                      <span
                        key={c}
                        className="rounded-[6px] border border-arena-border2 bg-arena-raised px-[9px] py-[4px] text-[12px] text-arena-dim"
                      >
                        {c}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </Panel>
  );
}
