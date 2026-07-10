import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { useSettings, useUpdateSettings } from "../api/hooks";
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
        <ArenaAnalyticsRow />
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

/** Editable path setting — the only writable row on this page (everything
 * else here is a read-only reflection of GET /health). Adds faction/race/
 * rated-or-skirmish/MMR/rating to matches that correlate against the
 * addon's recorded history (see analyzer/arena_analytics.py); optional,
 * null means the feature is off. */
function ArenaAnalyticsRow() {
  const { data } = useSettings();
  const update = useUpdateSettings();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");

  useEffect(() => {
    if (data && !editing) setDraft(data.arenaAnalyticsPath ?? "");
  }, [data, editing]);

  const save = () => {
    update.mutate(draft.trim() || null, { onSuccess: () => setEditing(false) });
  };
  const cancel = () => {
    setDraft(data?.arenaAnalyticsPath ?? "");
    setEditing(false);
  };
  const errorMsg = update.error instanceof Error ? update.error.message : null;

  return (
    <div className="border-t border-arena-rowline py-[10px] text-[13px]">
      <div className="flex items-center justify-between gap-3">
        <span className="text-arena-muted">ArenaAnalytics SavedVariables</span>
        {!editing && (
          <div className="flex min-w-0 items-center gap-2">
            <span
              className="max-w-[380px] truncate font-display text-arena-dim"
              title={data?.arenaAnalyticsPath ?? undefined}
            >
              {data?.arenaAnalyticsPath ?? "not set"}
            </span>
            <button
              onClick={() => setEditing(true)}
              className="flex-shrink-0 rounded-md border border-arena-border2 px-[9px] py-[3px] text-[11px] text-arena-muted hover:text-arena-dim"
            >
              Edit
            </button>
          </div>
        )}
      </div>
      {editing && (
        <div className="mt-2 flex items-center gap-2">
          <input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="C:\...\WTF\Account\<ACCOUNT>\<Realm>\<Character>\SavedVariables\ArenaAnalytics.lua"
            autoFocus
            className="min-w-0 flex-1 rounded-lg border border-arena-border2 bg-arena-black px-3 py-[7px] font-display text-[12px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
          />
          <button
            onClick={save}
            disabled={update.isPending}
            className="flex-shrink-0 rounded-md bg-arena-gold px-3 py-[7px] text-[12px] font-bold text-[#1c1206] disabled:opacity-50"
          >
            {update.isPending ? "Saving…" : "Save"}
          </button>
          <button
            onClick={cancel}
            className="flex-shrink-0 text-[12px] text-arena-faint hover:text-arena-dim"
          >
            Cancel
          </button>
        </div>
      )}
      {errorMsg && (
        <div className="mt-[6px] text-[12px] text-arena-bad">{errorMsg}</div>
      )}
      <div className="mt-[6px] text-[11px] leading-[1.4] text-arena-faint">
        Adds faction, race, rated/skirmish, MMR, and rating to matches that
        correlate against the addon's recorded history — none of which are
        in the combat log itself. Leave blank to turn this off.
      </div>
    </div>
  );
}
