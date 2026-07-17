/**
 * Thin `fetch` wrappers for the character-claim endpoints
 * (`backend/app/routers/characters.py`), same `Authorization: Bearer`
 * pattern as `uploader.ts`'s `submit`/`pollJob`. No retry/backoff here (
 * unlike uploader.ts) - these are short, interactive, user-initiated calls
 * from the Characters tab, not an unattended background upload.
 */

import type { AppConfig, ClaimedCharacter, ClaimSession } from "@shared/types";

function joinUrl(base: string, suffix: string): string {
  return base.replace(/\/+$/, "") + suffix;
}

async function call<T>(cfg: AppConfig, path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(joinUrl(cfg.backendUrl, path), {
    ...init,
    headers: { Authorization: `Bearer ${cfg.apiKey}`, ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    throw new Error(`${path} failed: HTTP ${res.status}`);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export function startClaim(cfg: AppConfig): Promise<ClaimSession> {
  return call<ClaimSession>(cfg, "/characters/claims", { method: "POST" });
}

export function confirmClaim(
  cfg: AppConfig,
  claimId: string,
  guid: string,
  name: string
): Promise<ClaimSession> {
  return call<ClaimSession>(cfg, `/characters/claims/${claimId}/confirm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ guid, name }),
  });
}

export function listCharacters(cfg: AppConfig): Promise<ClaimedCharacter[]> {
  return call<ClaimedCharacter[]>(cfg, "/characters");
}

export function setActiveCharacter(cfg: AppConfig, characterId: string): Promise<void> {
  return call<void>(cfg, "/characters/active", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ characterId }),
  });
}

export function unclaimCharacter(cfg: AppConfig, characterId: string): Promise<void> {
  return call<void>(cfg, `/characters/${characterId}`, { method: "DELETE" });
}
