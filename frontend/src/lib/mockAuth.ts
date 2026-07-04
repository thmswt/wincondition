// Mock login: real account auth lands later (per CLAUDE.md's "real
// implementation is later" scope note on Comps). For now this is a plain
// client-side toggle backed by localStorage - "logged in" just means "treat
// this player name as me" so pages can be built against the real shape
// (personalized-by-detected-player) without a backend auth system yet.
//
// Backed by useSyncExternalStore (not useState) so every component calling
// this hook - the sidebar's toggle and any page reading the login state -
// stays in sync: the sidebar is mounted alongside routed pages, not
// remounted on navigation, so a plain per-component useState wouldn't
// propagate a toggle from one to the other.
import { useCallback, useSyncExternalStore } from "react";

const KEY = "arenacoach.mockPlayer";
const listeners = new Set<() => void>();

function getSnapshot(): string | null {
  return localStorage.getItem(KEY);
}

function setPlayer(name: string | null) {
  if (name) localStorage.setItem(KEY, name);
  else localStorage.removeItem(KEY);
  listeners.forEach((cb) => cb());
}

function subscribe(cb: () => void) {
  listeners.add(cb);
  return () => listeners.delete(cb);
}

export function useMockLogin() {
  const player = useSyncExternalStore(subscribe, getSnapshot);

  const login = useCallback((name: string) => setPlayer(name), []);
  const logout = useCallback(() => setPlayer(null), []);

  return { player, loggedIn: !!player, login, logout };
}
