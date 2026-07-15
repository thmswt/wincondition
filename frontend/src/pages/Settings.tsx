import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import {
  useApiKeys,
  useAuth,
  useChangePassword,
  useCreateApiKey,
  useHealth,
  useRevokeApiKey,
  useSettings,
  useUpdateSettings,
} from "../api/hooks";
import type { ApiKeyCreated } from "../api/types";
import { ClassGlyph, ErrorNote, PageHeader, Panel } from "../components/ui";
import { classColor } from "../lib/wow";

/** "Thunderstrike-EU" -> "Thunderstrike (EU)" (ARF >= 1.7 player.server's
 * raw "Realm-REGION" form). Returns the raw string unchanged if it doesn't
 * carry a region suffix. */
function formatRealm(raw: string | null): string | null {
  if (!raw) return null;
  const idx = raw.lastIndexOf("-");
  if (idx === -1) return raw;
  return `${raw.slice(0, idx)} (${raw.slice(idx + 1)})`;
}

interface UncuratedSpell {
  spellID: number | null;
  name: string;
  class: string | null;
  category: string | null;
  description: string | null;
}

export default function Settings() {
  const { data } = useHealth();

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
          ACCOUNT
        </div>
        <AccountRows />
        <ChangePasswordForm />
      </Panel>

      <Panel className="mt-5 max-w-[720px] p-5">
        <div className="mb-3 font-display text-[10px] tracking-[1.5px] text-arena-gold">
          DATA IMPORT
        </div>
        <ArenaAnalyticsRow />
      </Panel>

      <Panel className="mt-5 max-w-[720px] p-5">
        <div className="mb-3 font-display text-[10px] tracking-[1.5px] text-arena-gold">
          API KEYS
        </div>
        <div className="mb-3 text-[12px] leading-[1.4] text-arena-faint">
          Used by the desktop log-watcher client to upload matches to your
          account. Treat a key like a password — anyone with it can upload
          matches as you.
        </div>
        <ApiKeysPanel />
      </Panel>

      <Panel className="mt-5 max-w-[720px] p-5">
        <div className="mb-3 font-display text-[10px] tracking-[1.5px] text-arena-gold">
          SYSTEM STATUS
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

function ApiKeysPanel() {
  const { data: keys } = useApiKeys();
  const create = useCreateApiKey();
  const revoke = useRevokeApiKey();
  const [label, setLabel] = useState("");
  const [justCreated, setJustCreated] = useState<ApiKeyCreated | null>(null);

  const handleCreate = () => {
    create.mutate(label.trim() || undefined, {
      onSuccess: (k) => {
        setJustCreated(k);
        setLabel("");
      },
    });
  };

  return (
    <div>
      {justCreated && (
        <div className="mb-3 rounded-lg border border-arena-gold/40 bg-arena-gold/10 p-3">
          <div className="mb-1 text-[12px] font-bold text-arena-gold">
            Copy this key now — it won't be shown again.
          </div>
          <div className="flex items-center gap-2">
            <code className="min-w-0 flex-1 truncate rounded bg-arena-black px-2 py-1 font-display text-[12px] text-arena-text">
              {justCreated.key}
            </code>
            <button
              onClick={() => navigator.clipboard.writeText(justCreated.key)}
              className="flex-shrink-0 rounded-md border border-arena-border2 px-[9px] py-[3px] text-[11px] text-arena-muted hover:text-arena-dim"
            >
              Copy
            </button>
            <button
              onClick={() => setJustCreated(null)}
              className="flex-shrink-0 rounded-md border border-arena-border2 px-[9px] py-[3px] text-[11px] text-arena-muted hover:text-arena-dim"
            >
              Done
            </button>
          </div>
        </div>
      )}

      <div className="flex items-center gap-2">
        <input
          value={label}
          onChange={(e) => setLabel(e.target.value)}
          placeholder='Label (e.g. "home PC")'
          className="min-w-0 flex-1 rounded-lg border border-arena-border2 bg-arena-black px-3 py-[7px] font-display text-[12px] text-arena-text placeholder:text-arena-faint focus:outline-none focus:ring-1 focus:ring-arena-gold/40"
        />
        <button
          onClick={handleCreate}
          disabled={create.isPending}
          className="flex-shrink-0 rounded-md bg-arena-gold px-3 py-[7px] text-[12px] font-bold text-[#1c1206] disabled:opacity-50"
        >
          {create.isPending ? "Generating…" : "Generate new key"}
        </button>
      </div>
      {create.error && <ErrorNote error={create.error} />}

      <div className="mt-3">
        {keys && keys.length === 0 && (
          <div className="py-2 text-[13px] text-arena-muted">
            No API keys yet.
          </div>
        )}
        {keys?.map((k) => (
          <div
            key={k.id}
            className={`border-t border-arena-rowline py-[10px] text-[13px] ${
              k.revokedAt ? "opacity-50" : ""
            }`}
          >
            <div className="flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="truncate font-display text-arena-dim">
                  {k.label || "(unlabeled)"}{" "}
                  <span className="text-arena-faint">
                    {k.keyPrefix}••••••••
                  </span>
                </div>
                <div className="mt-[2px] text-[11px] text-arena-faint">
                  created {new Date(k.createdAt).toLocaleDateString()} · last
                  used{" "}
                  {k.lastUsedAt
                    ? new Date(k.lastUsedAt).toLocaleDateString()
                    : "never"}
                </div>
              </div>
              {k.revokedAt ? (
                <span className="flex-shrink-0 text-[11px] text-arena-faint">
                  Revoked
                </span>
              ) : (
                <button
                  onClick={() => revoke.mutate(k.id)}
                  disabled={revoke.isPending}
                  className="flex-shrink-0 rounded-md border border-arena-bad/40 px-[9px] py-[3px] text-[11px] text-arena-bad hover:bg-arena-bad/10 disabled:opacity-50"
                >
                  Revoke
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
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

/** Email (read-only) + the claimed character (name · realm, read-only — set
 * at signup, no edit UI yet) with its inferred class glyph. */
function AccountRows() {
  const { data: user } = useAuth();
  const realm = formatRealm(user?.characterRealm ?? null);

  return (
    <>
      <Row label="Email" value={user?.email ?? "…"} />
      <div className="flex items-center justify-between border-t border-arena-rowline py-[10px] text-[13px]">
        <div>
          <div className="text-arena-muted">Character</div>
          <div className="mt-[2px] text-[11px] text-arena-faint">
            Set at signup — used to show your win/loss record in Comps
          </div>
        </div>
        {user?.displayName ? (
          <div className="flex items-center gap-2">
            <ClassGlyph cls={user.characterClass} size={18} />
            <span
              className="font-display"
              style={{ color: classColor(user.characterClass) }}
            >
              {user.displayName}
              {realm && (
                <span className="text-arena-faint"> · {realm}</span>
              )}
            </span>
          </div>
        ) : (
          <span className="font-display text-arena-dim">not set</span>
        )}
      </div>
    </>
  );
}

/** Current/new/confirm password fields, clears on success. `newPassword`'s
 * 8-char minimum is enforced server-side (routers/auth.py); the confirm
 * field is a client-only guard against typos, not sent to the API. */
function ChangePasswordForm() {
  const change = useChangePassword();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [done, setDone] = useState(false);

  const mismatch = confirm.length > 0 && next !== confirm;
  const canSubmit =
    current && next.length >= 8 && next === confirm && !change.isPending;

  const submit = () => {
    setDone(false);
    change.mutate(
      { currentPassword: current, newPassword: next },
      {
        onSuccess: () => {
          setCurrent("");
          setNext("");
          setConfirm("");
          setDone(true);
        },
      }
    );
  };

  return (
    <form
      className="flex flex-col gap-3 py-[10px]"
      onSubmit={(e) => {
        e.preventDefault();
        if (canSubmit) submit();
      }}
    >
      <label className="flex flex-col gap-[6px]">
        <span className="text-[13px] text-arena-muted">Current password</span>
        <input
          type="password"
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
          className="rounded-lg border border-arena-border2 bg-arena-black px-3 py-[7px] font-display text-[12px] text-arena-text outline-none focus:border-arena-gold/50"
        />
      </label>
      <label className="flex flex-col gap-[6px]">
        <span className="text-[13px] text-arena-muted">
          New password
          <span className="ml-2 text-[11px] text-arena-faint">
            8+ characters
          </span>
        </span>
        <input
          type="password"
          value={next}
          onChange={(e) => setNext(e.target.value)}
          className="rounded-lg border border-arena-border2 bg-arena-black px-3 py-[7px] font-display text-[12px] text-arena-text outline-none focus:border-arena-gold/50"
        />
      </label>
      <label className="flex flex-col gap-[6px]">
        <span className="text-[13px] text-arena-muted">
          Confirm new password
        </span>
        <input
          type="password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          className="rounded-lg border border-arena-border2 bg-arena-black px-3 py-[7px] font-display text-[12px] text-arena-text outline-none focus:border-arena-gold/50"
        />
      </label>

      {mismatch && (
        <div className="text-[12px] text-arena-bad">Passwords don't match.</div>
      )}
      {change.error && <ErrorNote error={change.error} />}
      {done && (
        <div className="text-[12px] text-arena-good">Password updated.</div>
      )}

      <button
        type="submit"
        disabled={!canSubmit}
        className="w-fit rounded-md bg-arena-gold px-3 py-[7px] text-[12px] font-bold text-[#1c1206] disabled:opacity-50"
      >
        {change.isPending ? "Updating…" : "Update password"}
      </button>
    </form>
  );
}

/** Adds faction/race/rated-or-skirmish/MMR/rating to matches that correlate
 * against the addon's recorded history (see analyzer/arena_analytics.py);
 * optional, null means the feature is off. */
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
