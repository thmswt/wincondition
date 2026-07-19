/**
 * One-time password-login bootstrap for the desktop client.
 *
 * The backend's session cookie (`backend/app/routers/auth.py`'s
 * `POST /auth/login`) is designed for a browser tab, not this app's main
 * process — there's no `BrowserWindow`/cookie-jar involved in
 * `watcher/uploader.ts`'s or `watcher/claims-api.ts`'s plain `fetch` calls,
 * so holding onto that cookie long-term the way the web app does isn't a
 * good fit. Instead, password auth is spent immediately on minting a normal
 * API key (`POST /auth/api-keys`, cookie-only per that route's own
 * `get_current_web_user` dependency) - the same Bearer credential the rest
 * of this app already uses and persists via config.ts's `updateConfig`.
 * The cookie itself is discarded right after.
 *
 * A raw key's value is only ever returned once, at creation - the backend
 * never stores it in recoverable form (`api_keys.key_hash`, a one-way hash),
 * so a later login genuinely cannot "reuse" an earlier session's key, only
 * mint a fresh one. What IS avoidable is the sprawl: every "Log out" +
 * log-in-again cycle would otherwise leave the previous key alive
 * (unrevoked) in the web app's Settings -> API Keys list forever. So this
 * revokes any existing "WinCondition Desktop Client" key(s) first - there's
 * only ever one live at a time, replaced on each login rather than
 * accumulating.
 */

import type { AppConfig } from "@shared/types";

const KEY_LABEL = "WinCondition Desktop Client";

function joinUrl(base: string, suffix: string): string {
  return base.replace(/\/+$/, "") + suffix;
}

interface ApiKeyListItem {
  id: string;
  label: string | null;
  revokedAt: string | null;
}

/** Revokes every not-already-revoked key labeled KEY_LABEL, so a repeated
 * login never leaves more than one of this app's own keys alive. Best-
 * effort: a failure here must never block login itself (worst case, one
 * extra key lingers - annoying, not broken) - the caller only cares that
 * this settles, not whether it found anything to clean up. */
async function revokeExistingDesktopKeys(base: string, sessionCookie: string): Promise<void> {
  try {
    const res = await fetch(joinUrl(base, "/auth/api-keys"), {
      headers: { Cookie: sessionCookie },
    });
    if (!res.ok) return;
    const keys = (await res.json()) as ApiKeyListItem[];
    const stale = keys.filter((k) => k.label === KEY_LABEL && !k.revokedAt);
    await Promise.all(
      stale.map((k) =>
        fetch(joinUrl(base, `/auth/api-keys/${k.id}`), {
          method: "DELETE",
          headers: { Cookie: sessionCookie },
        })
      )
    );
  } catch {
    // best-effort - see docstring above
  }
}

/** Logs in with the same email/password as the web app and returns a fresh
 * API key, ready to store via `updateConfig({ apiKey })`. Throws a plain
 * `Error` with a message safe to show directly in the UI on any failure
 * (wrong password, unreachable backend, ...). */
export async function login(
  cfg: AppConfig,
  email: string,
  password: string
): Promise<string> {
  const loginRes = await fetch(joinUrl(cfg.backendUrl, "/auth/login"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!loginRes.ok) {
    if (loginRes.status === 401) {
      throw new Error("invalid email or password");
    }
    throw new Error(`login failed: HTTP ${loginRes.status}`);
  }

  const setCookie = loginRes.headers.get("set-cookie");
  if (!setCookie) {
    throw new Error("login succeeded but no session cookie was returned");
  }
  const sessionCookie = setCookie.split(";")[0]; // "ac_session=<value>", drop attributes

  await revokeExistingDesktopKeys(cfg.backendUrl, sessionCookie);

  const keyRes = await fetch(joinUrl(cfg.backendUrl, "/auth/api-keys"), {
    method: "POST",
    headers: { "Content-Type": "application/json", Cookie: sessionCookie },
    body: JSON.stringify({ label: KEY_LABEL }),
  });
  if (!keyRes.ok) {
    throw new Error(`couldn't create an API key: HTTP ${keyRes.status}`);
  }
  const data = (await keyRes.json()) as { key: string };
  return data.key;
}
