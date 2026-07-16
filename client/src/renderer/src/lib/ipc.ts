/** Thin hooks over the `window.arenamind` bridge (preload/index.ts) — no
 * react-query here, the client app is small enough that plain
 * useState/useEffect subscriptions are clearer than pulling in a data
 * library for a handful of IPC calls. */

import { useCallback, useEffect, useState } from "react";
import type { AppConfig, DetectedLogDir, UploadRecord, WatcherStatus } from "@shared/types";

const bridge = () => window.arenamind;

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
    return () => {
      cancelled = true;
    };
  }, []);

  const update = useCallback(async (patch: Partial<AppConfig>) => {
    const next = await bridge().updateConfig(patch);
    setConfig(next);
  }, []);

  return [config, update];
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

export const actions = {
  browseForLogDir: () => bridge().browseForLogDir(),
  browseForArenaAnalyticsFile: () => bridge().browseForArenaAnalyticsFile(),
  startWatching: () => bridge().startWatching(),
  stopWatching: () => bridge().stopWatching(),
  retryUpload: (id: string) => bridge().retryUpload(id),
};
