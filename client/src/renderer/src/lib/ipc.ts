/** Thin hooks over the `window.wincondition` bridge (preload/index.ts) — no
 * react-query here, the client app is small enough that plain
 * useState/useEffect subscriptions are clearer than pulling in a data
 * library for a handful of IPC calls. */

import { useCallback, useEffect, useState } from "react";
import type {
  AppConfig,
  ClaimedCharacter,
  ClaimSession,
  DetectedLogDir,
  MatchSummary,
  ResolvedTheme,
  UploadRecord,
  WatcherStatus,
} from "@shared/types";

const bridge = () => window.wincondition;

export function useWatcherStatus(): WatcherStatus | null {
  const [status, setStatus] = useState<WatcherStatus | null>(null);

  useEffect(() => {
    let cancelled = false;
    bridge()
      .getStatus()
      .then((s) => !cancelled && setStatus(s));
    const unsubscribe = bridge().onStatus((s) => !cancelled && setStatus(s));
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  return status;
}

export function useUploadHistory(): UploadRecord[] {
  const [uploads, setUploads] = useState<UploadRecord[]>([]);

  useEffect(() => {
    let cancelled = false;
    bridge()
      .getUploads()
      .then((u) => !cancelled && setUploads(u));
    const unsubscribe = bridge().onUploads((u) => !cancelled && setUploads(u));
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  return uploads;
}

export function useConfig(): [AppConfig | null, (patch: Partial<AppConfig>) => Promise<void>] {
  const [config, setConfig] = useState<AppConfig | null>(null);

  useEffect(() => {
    let cancelled = false;
    bridge()
      .getConfig()
      .then((c) => !cancelled && setConfig(c));
    // Every useConfig() call site has its own independent useState, so a
    // write from one (e.g. Login.tsx's updateConfig({ apiKey })) is
    // otherwise invisible to another (App.tsx's login gate) until this
    // pushes it - see main/index.ts's setConfig().
    const unsubscribe = bridge().onConfigChanged((c) => !cancelled && setConfig(c));
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  const update = useCallback(async (patch: Partial<AppConfig>) => {
    const next = await bridge().updateConfig(patch);
    setConfig(next);
  }, []);

  return [config, update];
}

/** Resolved (never "system") theme, driven by the main process's
 * `nativeTheme` (main/theme.ts) — also applies `data-theme` on <html> as a
 * side effect, since this is the only consumer and every arena-* Tailwind
 * color/CSS variable reacts to that attribute (index.css). */
export function useResolvedTheme(): ResolvedTheme {
  const [resolved, setResolved] = useState<ResolvedTheme>(
    () => (document.documentElement.dataset.theme as ResolvedTheme | undefined) ?? "dark"
  );

  useEffect(() => {
    let cancelled = false;
    const apply = (r: ResolvedTheme) => {
      if (cancelled) return;
      setResolved(r);
      document.documentElement.dataset.theme = r;
    };
    bridge()
      .getResolvedTheme()
      .then(apply);
    const unsubscribe = bridge().onThemeResolved(apply);
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  return resolved;
}

export function useDetectedLogDirs(): DetectedLogDir[] {
  const [dirs, setDirs] = useState<DetectedLogDir[]>([]);
  useEffect(() => {
    let cancelled = false;
    bridge()
      .detectLogDirs()
      .then((d) => !cancelled && setDirs(d));
    return () => {
      cancelled = true;
    };
  }, []);
  return dirs;
}

export function useClaimStatus(): ClaimSession | null {
  const [session, setSession] = useState<ClaimSession | null>(null);

  useEffect(() => {
    let cancelled = false;
    bridge()
      .getClaimStatus()
      .then((s) => !cancelled && setSession(s));
    const unsubscribe = bridge().onClaimStatus((s) => !cancelled && setSession(s));
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  return session;
}

/** Not push-updated like the watcher/upload hooks above (no server-side
 * event source to subscribe to) - callers refetch explicitly, e.g. after
 * `actions.setActiveCharacter`/`unclaimCharacter` settle. */
export function useCharacters(): [ClaimedCharacter[], () => Promise<void>] {
  const [characters, setCharacters] = useState<ClaimedCharacter[]>([]);

  const refresh = useCallback(async () => {
    setCharacters(await bridge().listCharacters());
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return [characters, refresh];
}

/** Every one of this user's matches (Watcher.tsx's "All matches" view) —
 * unlike the hooks above, this never fetches on its own; the caller decides
 * when it's actually needed (e.g. only once the user switches to that view)
 * so simply having Watcher.tsx mounted doesn't generate backend traffic for
 * a view the user isn't looking at. */
export function useAllMatches(): {
  matches: MatchSummary[];
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
} {
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setMatches(await bridge().listMatches());
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  return { matches, loading, error, refresh };
}

export const actions = {
  loginWithPassword: (email: string, password: string) =>
    bridge().loginWithPassword(email, password),
  browseForLogDir: () => bridge().browseForLogDir(),
  browseForArenaAnalyticsFile: () => bridge().browseForArenaAnalyticsFile(),
  startWatching: () => bridge().startWatching(),
  stopWatching: () => bridge().stopWatching(),
  retryUpload: (id: string) => bridge().retryUpload(id),
  startClaim: () => bridge().startClaim(),
  cancelClaim: () => bridge().cancelClaim(),
  setActiveCharacter: (characterId: string) => bridge().setActiveCharacter(characterId),
  unclaimCharacter: (characterId: string) => bridge().unclaimCharacter(characterId),
};
