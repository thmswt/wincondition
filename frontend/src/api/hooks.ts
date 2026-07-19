// TanStack Query hooks — the frontend's entire server-state layer. One hook per
// backend endpoint; components never call fetch directly.
import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api, ApiError } from "./client";
import type {
  AdminUserSummary,
  ApiKeyCreated,
  ApiKeySummary,
  ArenaPrinciplesDoc,
  ArfDocument,
  AuthUser,
  ChatHistory,
  ChatReply,
  ClaimedCharacter,
  ClassGuide,
  ClassGuideSummary,
  ClientLatestVersion,
  CoachingPayload,
  CoachingReport,
  CompTierList,
  DashboardStats,
  HealthStatus,
  InviteCreated,
  InviteSummary,
  MatchAnnotation,
  MatchSummary,
  MatchupGuide,
  MatchupGuideInput,
  Mistake,
  MistakeTaxonomyDoc,
  ReplayPayload,
  Role,
  SpellIndex,
  SpellRecord,
  WatcherStatus,
} from "./types";

// --- auth -------------------------------------------------------------------

/** `null` = confirmed logged-out (401 from /auth/me); `undefined` while
 * loading. A genuine network/5xx error still surfaces via `isError`, it's
 * not swallowed here — only 401 is treated as "not authenticated." */
export function useAuth() {
  return useQuery({
    queryKey: ["auth", "me"],
    queryFn: async (): Promise<AuthUser | null> => {
      try {
        return await api.get<AuthUser>("/auth/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
  });
}

/** Updates the ["auth","me"] cache entry for both audiences that need it:
 * components already mounted and subscribed (Sidebar, RequireAuth - must be
 * set BEFORE clear(), which destroys the query object those subscriptions
 * point to; setting after clear() would build a disconnected replacement
 * query that already-mounted observers never learn about) and components
 * that mount fresh afterward (e.g. LoginPage right after signup - reads
 * whatever's in the cache at construction time, so needs it set again after
 * clear() rebuilds an empty cache). clear() itself nukes every other cache
 * key (["matches"], ["dashboard"], ["comps", ...]) - none carry a user id
 * today, so switching accounts in the same tab without a hard reload could
 * otherwise briefly serve the previous user's cached data. */
function _setAuthUser(qc: ReturnType<typeof useQueryClient>, user: AuthUser | null) {
  qc.setQueryData(["auth", "me"], user);
  qc.clear();
  qc.setQueryData(["auth", "me"], user);
}

export function useSignup() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      email: string;
      password: string;
      inviteToken: string;
      displayName?: string;
    }) => api.post<AuthUser>("/auth/signup", body),
    onSuccess: (user) => _setAuthUser(qc, user),
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      api.post<AuthUser>("/auth/login", body),
    onSuccess: (user) => _setAuthUser(qc, user),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post("/auth/logout"),
    onSuccess: () => _setAuthUser(qc, null),
  });
}

export function useChangePassword() {
  return useMutation({
    mutationFn: (body: { currentPassword: string; newPassword: string }) =>
      api.post("/auth/change-password", body),
  });
}

export function useApiKeys() {
  return useQuery({
    queryKey: ["auth", "api-keys"],
    queryFn: () => api.get<ApiKeySummary[]>("/auth/api-keys"),
  });
}

export function useCreateApiKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (label?: string) =>
      api.post<ApiKeyCreated>("/auth/api-keys", { label }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["auth", "api-keys"] }),
  });
}

export function useRevokeApiKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del(`/auth/api-keys/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["auth", "api-keys"] }),
  });
}

// --- admin (invite management + basic user management) ---------------------

export function useInvites() {
  return useQuery({
    queryKey: ["admin", "invites"],
    queryFn: () => api.get<InviteSummary[]>("/admin/invites"),
  });
}

export function useCreateInvite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (email: string) =>
      api.post<InviteCreated>("/admin/invites", { email }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "invites"] }),
  });
}

export function useRevokeInvite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del(`/admin/invites/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "invites"] }),
  });
}

export function useAdminUsers() {
  return useQuery({
    queryKey: ["admin", "users"],
    queryFn: () => api.get<AdminUserSummary[]>("/admin/users"),
  });
}

export function useUpdateUserRole() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, role }: { id: string; role: Role }) =>
      api.patch(`/admin/users/${id}/role`, { role }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "users"] }),
  });
}

export function useUpdateUserActive() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, isActive }: { id: string; isActive: boolean }) =>
      api.patch(`/admin/users/${id}/active`, { isActive }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "users"] }),
  });
}

// --- characters (claimed via the desktop watcher client) ------------------

export function useCharacters() {
  return useQuery({
    queryKey: ["characters"],
    queryFn: () => api.get<ClaimedCharacter[]>("/characters"),
  });
}

export function useSetActiveCharacter() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (characterId: string) =>
      api.post("/characters/active", { characterId }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["characters"] });
      qc.invalidateQueries({ queryKey: ["comps"] });
    },
  });
}

export function useUnclaimCharacter() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del(`/characters/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["characters"] });
      qc.invalidateQueries({ queryKey: ["comps"] });
    },
  });
}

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

/** Personalized server-side from the authenticated user's claimed
 * characters (backend/app/comps.py) - no player name to pass. */
export function useComps(bracket: string) {
  return useQuery({
    queryKey: ["comps", bracket],
    queryFn: () => api.get<CompTierList>(`/comps?bracket=${bracket}`),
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

// --- health / meta --------------------------------------------------------

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => api.get<HealthStatus>("/health"),
  });
}

/** Public — no auth required, used from the pre-login landing page. */
export function useClientLatestVersion() {
  return useQuery({
    queryKey: ["client", "latest-version"],
    queryFn: () => api.get<ClientLatestVersion>("/client/latest-version"),
    staleTime: 5 * 60 * 1000,
  });
}

// --- live combat-log watcher ---------------------------------------------

/** `enabled` (default true) should be `health?.watcherEnabled` wherever the
 * caller has already loaded /health - the watcher router isn't even mounted
 * when WINCONDITION_STORAGE=postgres, so polling it there just 404s forever. */
export function useWatcherStatus(enabled = true) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: ["watcher"],
    queryFn: () => api.get<WatcherStatus>("/watcher/status"),
    enabled,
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

