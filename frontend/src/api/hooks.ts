// TanStack Query hooks — the frontend's entire server-state layer. One hook per
// backend endpoint; components never call fetch directly.
import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "./client";
import type {
  ArenaPrinciplesDoc,
  ArfDocument,
  AppSettings,
  ChatHistory,
  ChatReply,
  ClassGuide,
  ClassGuideSummary,
  CoachingPayload,
  CoachingReport,
  CompTierList,
  DashboardStats,
  MatchAnnotation,
  MatchSummary,
  MatchupGuide,
  MatchupGuideInput,
  Mistake,
  MistakeTaxonomyDoc,
  ReplayPayload,
  SpellIndex,
  SpellRecord,
  WatcherStatus,
} from "./types";

export function useMatches() {
  return useQuery({
    queryKey: ["matches"],
    queryFn: () => api.get<MatchSummary[]>("/matches"),
  });
}

/** Newest `limit` matches only — for the Dashboard's "recent matches" list,
 * which doesn't need (and shouldn't pay for) the full history. */
export function useRecentMatches(limit: number) {
  return useQuery({
    queryKey: ["matches", "recent", limit],
    queryFn: () => api.get<MatchSummary[]>(`/matches?limit=${limit}`),
  });
}

/** Dashboard aggregate stats (match count, win rate, avg mistakes/game) —
 * computed server-side, not derived from useMatches()'s full list. */
export function useDashboardStats() {
  return useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api.get<DashboardStats>("/dashboard"),
  });
}

export function useMatch(id: string | undefined) {
  return useQuery({
    queryKey: ["match", id],
    queryFn: () => api.get<ArfDocument>(`/matches/${id}`),
    enabled: !!id,
  });
}

/** ARF-seconds window (gate-open relative). Omit for the whole match. */
export interface ReplayRange {
  from?: number;
  to?: number;
}

/**
 * Replay scrubber data. An optional `range` windows the time-series sections
 * server-side (`?from=&to=`, pushed down to Timescale on the Postgres
 * backend — see backend/app/routers/matches.py) instead of fetching and
 * slicing the whole match client-side.
 */
export function useReplay(id: string | undefined, range?: ReplayRange) {
  const qs = new URLSearchParams();
  if (range?.from != null) qs.set("from", String(range.from));
  if (range?.to != null) qs.set("to", String(range.to));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";

  return useQuery({
    queryKey: ["match", id, "replay", range?.from ?? null, range?.to ?? null],
    queryFn: () => api.get<ReplayPayload>(`/matches/${id}/replay${suffix}`),
    enabled: !!id,
  });
}

export function useMistakes(id: string | undefined) {
  return useQuery({
    queryKey: ["match", id, "mistakes"],
    queryFn: () => api.get<Mistake[]>(`/matches/${id}/mistakes`),
    enabled: !!id,
  });
}

export function useCoaching(id: string | undefined) {
  return useQuery({
    queryKey: ["match", id, "coaching"],
    queryFn: () => api.get<CoachingPayload>(`/matches/${id}/coaching`),
    enabled: !!id,
  });
}

interface GenerateCoachingResponse {
  matchId: string;
  report: CoachingReport;
  generated: boolean;
  cached: boolean;
}

export function useGenerateCoaching(id: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (force?: boolean) =>
      api.post<GenerateCoachingResponse>(
        `/matches/${id}/coaching${force ? "?force=true" : ""}`
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["match", id, "coaching"] }),
  });
}

// --- Coach Chat -------------------------------------------------------------

export function useChatHistory(id: string | undefined) {
  return useQuery({
    queryKey: ["match", id, "chat"],
    queryFn: () => api.get<ChatHistory>(`/matches/${id}/chat`),
    enabled: !!id,
  });
}

/** `atSeconds` scopes the question to a Replay moment (see Chat.tsx) — grounds
 * the answer in a ±30s window of raw events around it plus match data
 * truncated to that point; omit for a regular whole-match question. */
export function useSendChatMessage(id: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ message, atSeconds }: { message: string; atSeconds?: number }) =>
      api.post<ChatReply>(`/matches/${id}/chat`, { message, atSeconds }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["match", id, "chat"] }),
  });
}

// --- Brain: matchup guides -----------------------------------------------

export function useGuides() {
  return useQuery({
    queryKey: ["guides"],
    queryFn: () => api.get<MatchupGuide[]>("/brain/guides"),
  });
}

export function useGuide(id: string | undefined) {
  return useQuery({
    queryKey: ["guide", id],
    queryFn: () => api.get<MatchupGuide>(`/brain/guides/${id}`),
    enabled: !!id,
  });
}

export function useCreateGuide() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: MatchupGuideInput) =>
      api.post<MatchupGuide>("/brain/guides", data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["guides"] }),
  });
}

export function useUpdateGuide(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: MatchupGuideInput) =>
      api.put<MatchupGuide>(`/brain/guides/${id}`, data),
    onSuccess: (g) => {
      qc.invalidateQueries({ queryKey: ["guides"] });
      qc.setQueryData(["guide", id], g);
    },
  });
}

export function useDeleteGuide() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del(`/brain/guides/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["guides"] }),
  });
}

// --- Brain: class & talent guides -----------------------------------------

export function useClassGuides() {
  return useQuery({
    queryKey: ["classguides"],
    queryFn: () => api.get<ClassGuideSummary[]>("/brain/classes"),
    staleTime: Infinity, // static Markdown content, doesn't change within a session
  });
}

export function useClassGuide(cls: string | undefined, spec: string | undefined) {
  return useQuery({
    queryKey: ["classguide", cls, spec],
    queryFn: () => api.get<ClassGuide>(`/brain/classes/${cls}/${spec}`),
    enabled: !!cls && !!spec,
    staleTime: Infinity,
  });
}

export function useArenaPrinciples() {
  return useQuery({
    queryKey: ["principles"],
    queryFn: () => api.get<ArenaPrinciplesDoc>("/brain/principles"),
    staleTime: Infinity, // static Markdown content, doesn't change within a session
  });
}

export function useMistakeTaxonomy() {
  return useQuery({
    queryKey: ["mistake-taxonomy"],
    queryFn: () => api.get<MistakeTaxonomyDoc>("/brain/mistakes"),
    staleTime: Infinity, // static Markdown content, doesn't change within a session
  });
}

// --- Comps: tier lists + per-player rollups ------------------------------

export function useComps(bracket: string, player: string | null) {
  return useQuery({
    queryKey: ["comps", bracket, player],
    queryFn: () => {
      const qs = new URLSearchParams({ bracket });
      if (player) qs.set("player", player);
      return api.get<CompTierList>(`/comps?${qs.toString()}`);
    },
  });
}

export function useSpells() {
  return useQuery({
    queryKey: ["spells"],
    queryFn: async (): Promise<SpellIndex> => {
      const list = await api.get<SpellRecord[]>("/spells");
      const byId = new Map<number, SpellRecord>();
      const byName = new Map<string, SpellRecord>();
      for (const r of list) {
        if (r.spellID != null) byId.set(r.spellID, r);
        if (r.name) byName.set(r.name.toLowerCase(), r);
      }
      return { byId, byName };
    },
    staleTime: Infinity, // the spell DB doesn't change within a session
  });
}

interface UploadResponse {
  jobId: string;
  status: string;
}

export interface JobStatus {
  jobId: string;
  status: "pending" | "running" | "done" | "failed";
  error: string | null;
  matchIds: string[];
  matchCount: number;
  /** Segments recognized as already-imported matches and skipped (not re-added). */
  skippedIds: string[];
  skippedCount: number;
}

export function useUploadMatch() {
  return useMutation({
    mutationFn: (file: File) => api.upload<UploadResponse>("/matches", file),
  });
}

/** Poll an ingestion job until it finishes; refreshes the match list on done. */
export function useJob(jobId: string | null) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api.get<JobStatus>(`/matches/jobs/${jobId}`),
    enabled: !!jobId,
    refetchInterval: (q) => {
      const s = q.state.data?.status;
      if (s === "done") {
        qc.invalidateQueries({ queryKey: ["matches"] });
        qc.invalidateQueries({ queryKey: ["dashboard"] });
        return false;
      }
      return s === "failed" ? false : 1500;
    },
  });
}

export function useDeleteMatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del(`/matches/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["matches"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });
}

/** Mark-for-review flag + notes — a partial update (omitted fields unchanged). */
export function useUpdateAnnotation(id: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: Partial<MatchAnnotation>) =>
      api.patch<MatchAnnotation>(`/matches/${id}`, patch),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["matches"] });
      qc.invalidateQueries({ queryKey: ["match", id] });
    },
  });
}

// --- live combat-log watcher ---------------------------------------------

export function useWatcherStatus() {
  const qc = useQueryClient();
  return useQuery({
    queryKey: ["watcher"],
    queryFn: () => api.get<WatcherStatus>("/watcher/status"),
    // Poll so the badge tracks online/recording transitions; refresh the match
    // list whenever the watcher reports a newly ingested match.
    refetchInterval: 3000,
    select: (s) => {
      qc.setQueryData(["watcher", "ingested"], (prev?: number) => {
        if (prev !== undefined && s.matchesIngested > prev) {
          qc.invalidateQueries({ queryKey: ["matches"] });
          qc.invalidateQueries({ queryKey: ["dashboard"] });
        }
        return s.matchesIngested;
      });
      return s;
    },
  });
}

export function useStartWatcher() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (fromStart?: boolean) =>
      api.post<WatcherStatus>("/watcher/start", { fromStart: !!fromStart }),
    onSuccess: (s) => qc.setQueryData(["watcher"], s),
  });
}

export function useStopWatcher() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<WatcherStatus>("/watcher/stop"),
    onSuccess: (s) => qc.setQueryData(["watcher"], s),
  });
}

// --- app settings ----------------------------------------------------------

export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<AppSettings>("/settings"),
  });
}

export function useUpdateSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (arenaAnalyticsPath: string | null) =>
      api.put<AppSettings>("/settings", { arenaAnalyticsPath }),
    onSuccess: (data) => qc.setQueryData(["settings"], data),
  });
}
