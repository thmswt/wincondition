import { useEffect, useState } from "react";
import { actions, useCharacters, useClaimStatus } from "../lib/ipc";
import { Badge, ErrorNote, PageHeader, Panel } from "../components/ui";
import type { ClaimedCharacter, ClaimSession } from "@shared/types";

/** "Thunderstrike-EU" -> "Thunderstrike (EU)" — mirrors
 * frontend/src/pages/Settings.tsx's formatRealm exactly (same ARF >= 1.7
 * player.server raw form). */
function formatRealm(raw: string | null): string | null {
  if (!raw) return null;
  const idx = raw.lastIndexOf("-");
  if (idx === -1) return raw;
  return `${raw.slice(0, idx)} (${raw.slice(idx + 1)})`;
}

export default function Characters() {
  const [characters, refresh] = useCharacters();
  const claim = useClaimStatus();
  const [startError, setStartError] = useState<string | null>(null);

  // No name/realm to type — the watcher detects the account's own character
  // live from the combat log's COMBATLOG_OBJECT_AFFILIATION_MINE flag (see
  // main/watcher/claim.ts), so the list just needs a refresh once a claim
  // settles.
  useEffect(() => {
    if (claim?.status === "confirmed") void refresh();
  }, [claim?.status, claim?.character?.id, refresh]);

  const start = async () => {
    setStartError(null);
    try {
      await actions.startClaim();
    } catch (err) {
      setStartError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="h-full overflow-auto px-8 pb-6">
      <PageHeader
        title="Characters"
        subtitle="Only claimed characters can upload matches under your account."
      />

      <Panel className="p-5">
        <ClaimPanel
          claim={claim}
          startError={startError}
          onStart={start}
          onCancel={() => void actions.cancelClaim()}
        />
      </Panel>

      <div className="mt-6">
        <div className="mb-2 font-display text-[10px] uppercase tracking-[1.5px] text-arena-gold">
          Claimed Characters
        </div>
        {characters.length === 0 ? (
          <div className="px-1 py-2 text-[13px] text-arena-muted">
            No characters claimed yet.
          </div>
        ) : (
          <Panel className="overflow-hidden">
            {characters.map((c) => (
              <CharacterRow key={c.id} character={c} onChanged={refresh} />
            ))}
          </Panel>
        )}
      </div>
    </div>
  );
}

function ClaimPanel({
  claim,
  startError,
  onStart,
  onCancel,
}: {
  claim: ClaimSession | null;
  startError: string | null;
  onStart: () => void;
  onCancel: () => void;
}) {
  if (claim?.status === "pending") {
    return (
      <div className="flex items-center justify-between gap-4">
        <div>
          <div className="text-[14px] font-bold">Waiting for activity…</div>
          <div className="mt-1 text-[12px] text-arena-muted">
            Cast a spell, attack something, or just keep playing — we'll
            detect your character from your combat log automatically. No
            need to type a name.
          </div>
        </div>
        <button
          onClick={onCancel}
          className="flex-none rounded-lg border border-arena-border2 px-4 py-[9px] text-[13px] text-arena-muted hover:text-arena-dim"
        >
          Cancel
        </button>
      </div>
    );
  }

  if (claim?.status === "expired" || claim?.status === "error") {
    return (
      <div className="flex items-center justify-between gap-4">
        <div>
          <div className="text-[14px] font-bold text-arena-bad">
            {claim.status === "expired" ? "No activity detected" : "Claim failed"}
          </div>
          <div className="mt-1 text-[12px] text-arena-muted">
            {claim.status === "error"
              ? claim.error
              : "Make sure the watcher is running and you're actively playing, then try again."}
          </div>
        </div>
        <button
          onClick={onStart}
          className="flex-none rounded-lg bg-arena-gold px-4 py-[9px] text-[13px] font-bold text-[#000000]"
        >
          Try again
        </button>
      </div>
    );
  }

  return (
    <div className="flex items-center justify-between gap-4">
      <div className="min-w-0">
        <div className="text-[14px] font-bold">Claim my character</div>
        <div className="mt-1 text-[12px] text-arena-muted">
          We verify ownership from your live combat log — no typing, just
          play. Supports multiple alts; claim each one separately.
        </div>
        {claim?.status === "confirmed" && claim.character && (
          <div className="mt-2 text-[12.5px] text-arena-good">
            ✓ {claim.character.name} claimed
          </div>
        )}
        {startError && (
          <div className="mt-2">
            <ErrorNote>{startError}</ErrorNote>
          </div>
        )}
      </div>
      <button
        onClick={onStart}
        className="flex-none rounded-lg bg-arena-gold px-4 py-[9px] text-[13px] font-bold text-[#000000]"
      >
        Claim my character
      </button>
    </div>
  );
}

function CharacterRow({
  character,
  onChanged,
}: {
  character: ClaimedCharacter;
  onChanged: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const realm = formatRealm(character.realm);

  const setActive = async () => {
    setBusy(true);
    try {
      await actions.setActiveCharacter(character.id);
    } finally {
      setBusy(false);
      void onChanged();
    }
  };

  const unclaim = async () => {
    setBusy(true);
    try {
      await actions.unclaimCharacter(character.id);
    } finally {
      setBusy(false);
      void onChanged();
    }
  };

  return (
    <div className="flex items-center justify-between gap-3 border-t border-arena-rowline px-4 py-3 text-[13px] first:border-t-0">
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <span className="truncate font-display text-arena-dim">{character.name}</span>
          {character.class && (
            <span className="text-[11px] text-arena-faint">{character.class}</span>
          )}
          {character.isActive && <Badge kind="success">Active</Badge>}
        </div>
        <div className="mt-[2px] text-[11px] text-arena-faint">
          {realm ? `${realm} · ` : ""}
          claimed {new Date(character.claimedAt).toLocaleDateString()}
        </div>
      </div>
      <div className="flex flex-none items-center gap-2">
        {!character.isActive && (
          <button
            onClick={() => void setActive()}
            disabled={busy}
            className="rounded-md border border-arena-border2 px-[9px] py-[3px] text-[11px] text-arena-muted hover:text-arena-dim disabled:opacity-50"
          >
            Set active
          </button>
        )}
        <button
          onClick={() => void unclaim()}
          disabled={busy}
          className="rounded-md border border-arena-bad/40 px-[9px] py-[3px] text-[11px] text-arena-bad hover:bg-arena-bad/10 disabled:opacity-50"
        >
          Unclaim
        </button>
      </div>
    </div>
  );
}
