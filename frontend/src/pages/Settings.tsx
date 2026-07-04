import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { PageHeader, Panel } from "../components/ui";
import { classColor } from "../lib/wow";

interface Health {
  status: string;
  version: string;
  outDir: string;
  spellsDb: boolean;
}

interface UncuratedSpell {
  spellID: number | null;
  name: string;
  class: string | null;
  category: string | null;
  description: string | null;
}

export default function Settings() {
  const { data } = useQuery({
    queryKey: ["health"],
    queryFn: () => api.get<Health>("/health"),
  });

  const { data: uncurated } = useQuery({
    queryKey: ["spells", "uncurated"],
    queryFn: () => api.get<UncuratedSpell[]>("/spells/uncurated"),
    refetchInterval: 60_000,
  });

  return (
    <div className="h-screen overflow-auto px-8 py-6">
      <PageHeader
        title="Settings"
        subtitle="Account, data import and coaching preferences."
      />
      <Panel className="max-w-[720px] p-5">
        <div className="mb-3 font-display text-[10px] tracking-[1.5px] text-arena-gold">
          BACKEND
        </div>
        <Row label="Status" value={data?.status ?? "…"} />
        <Row label="API version" value={data?.version ?? "…"} />
        <Row label="Data directory" value={data?.outDir ?? "…"} />
        <Row
          label="Spell DB loaded"
          value={data ? (data.spellsDb ? "yes" : "no") : "…"}
        />
      </Panel>

      <Panel className="mt-5 max-w-[720px] p-5">
        <div className="mb-3 flex items-center justify-between">
          <div className="font-display text-[10px] tracking-[1.5px] text-arena-gold">
            SPELLS NEEDING CURATION
          </div>
          <span className="font-display text-[11px] text-arena-dim">
            {uncurated ? uncurated.length : "…"}
          </span>
        </div>
        {uncurated && uncurated.length === 0 && (
          <div className="py-2 text-[13px] text-arena-muted">
            Nothing pending - every spell in the DB has been reviewed.
          </div>
        )}
        {uncurated && uncurated.length > 0 && (
          <div className="max-h-[420px] overflow-auto">
            {uncurated.map((s) => (
              <div
                key={s.spellID ?? s.name}
                className="border-t border-arena-rowline py-[10px] text-[13px]"
              >
                <div className="flex items-center justify-between">
                  <span className="font-display">{s.name}</span>
                  <span
                    className="font-display text-[11px]"
                    style={{ color: classColor(s.class) }}
                  >
                    {s.class ?? "unknown class"}
                  </span>
                </div>
                {s.description && (
                  <div className="mt-1 text-[12px] text-arena-muted">
                    {s.description}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between border-t border-arena-rowline py-[10px] text-[13px]">
      <span className="text-arena-muted">{label}</span>
      <span className="font-display text-arena-dim">{value}</span>
    </div>
  );
}
