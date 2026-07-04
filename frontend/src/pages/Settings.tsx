import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { PageHeader, Panel } from "../components/ui";

interface Health {
  status: string;
  version: string;
  outDir: string;
  spellsDb: boolean;
}

export default function Settings() {
  const { data } = useQuery({
    queryKey: ["health"],
    queryFn: () => api.get<Health>("/health"),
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
