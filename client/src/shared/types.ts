/** Types shared between main, preload, and renderer processes. */

export type WatcherState = "offline" | "online" | "recording";

export type Theme = "dark" | "light" | "system";
export type ResolvedTheme = "dark" | "light";

export interface AppConfig {
  apiKey: string;
  backendUrl: string;
  /** The React web app's own URL — a different origin/port from backendUrl
   * in dev (Vite serves it separately, default port 5173; the backend is a
   * separate uvicorn process, see config.ts's backendUrl comment). Used
   * only to build "open in web app" links (Watcher.tsx) - never called
   * directly, unlike backendUrl. */
  frontendUrl: string;
  wowLogDir: string;
  pollSeconds: number;
  autoStart: boolean;
  minimizeToTray: boolean;
  notifyOnUpload: boolean;
  /** Path to the ArenaAnalytics addon's SavedVariables .lua file, or "" if
   * not configured (faction/race/rated-or-skirmish/MMR/rating enrichment is
   * simply off — see uploader.ts's postSegment, which attaches this file's
   * current contents to every match upload when set). */
  arenaAnalyticsPath: string;
  /** "system" resolves via the main process's `nativeTheme` (main/theme.ts)
   * — the single source of truth, since the native titleBarOverlay can't be
   * driven by the renderer's own matchMedia. */
  theme: Theme;
}

export type UploadStatus = "queued" | "uploading" | "success" | "error";

export interface UploadRecord {
  id: string;
  startedAt: string;
  map: string;
  reason: string;
  lineCount: number;
  status: UploadStatus;
  error: string | null;
  matchCount: number | null;
  /** How many of matchCount's matches got ArenaAnalytics enrichment at
   * upload time - null if unknown (e.g. still uploading). Fewer than
   * matchCount doesn't mean failure: the addon only flushes its data on
   * /reload or exit, so a match uploaded before that just isn't in the
   * SavedVariables file yet (see backend/app/ingest.py's backfill, which
   * catches these up automatically later without a re-upload). */
  enrichedCount: number | null;
  /** Real server-side match ids this upload produced (empty while still
   * uploading, or for a segment that turned out to be a duplicate skip).
   * Lets a later upload's success recheck THIS row's enrichment status via
   * uploader.checkEnrichment() without the client re-deriving it itself -
   * see watcher/runtime.ts's refreshPendingEnrichment(). */
  matchIds: string[];
}

/** Lightweight per-match summary for the client's "All matches" browse view
 * (Watcher.tsx) — a small subset of the web app's full MatchSummary shape
 * (backend/app/routers/matches.py: list_matches -> store.list_summaries),
 * just what's needed to render a row + an "open in web app" link. */
export interface MatchSummary {
  id: string;
  map: string | null;
  date: string | null;
  time: string | null;
  friendlyComp: string | null;
  enemyComp: string | null;
  winner: string | null;
  matchType: string | null;
}

export interface CurrentMatch {
  map: string;
  startedAt: string | null;
}

export interface WatcherStatus {
  state: WatcherState;
  logDir: string;
  logFile: string | null;
  current: CurrentMatch | null;
  matchesSeen: number;
  uploadedCount: number;
  failedCount: number;
  queuedCount: number;
  error: string | null;
  message: string | null;
}

export interface DetectedLogDir {
  path: string;
  label: string;
}

export interface ClaimedCharacter {
  id: string;
  guid: string;
  name: string;
  class: string | null;
  realm: string | null;
  claimedAt: string;
  isActive: boolean;
}

// "error" is client-local only (a failed confirm request, e.g. offline) -
// the backend itself only ever reports pending/confirmed/expired.
export type ClaimSessionStatus = "pending" | "confirmed" | "expired" | "error";

export interface ClaimSession {
  claimId: string;
  status: ClaimSessionStatus;
  expiresAt: string;
  character: ClaimedCharacter | null;
  error?: string;
}

/** Renderer-facing bridge exposed by the preload script as `window.wincondition`. */
export interface WinConditionBridge {
  /** `process.platform` ("darwin" | "win32" | "linux" | ...), exposed so the
   * custom draggable title strip (App.tsx) can reserve space for the OS's
   * native window controls: left padding for macOS's traffic lights, right
   * padding for the Windows/Linux titleBarOverlay buttons — see
   * main/windows.ts. Typed as `string` (not `NodeJS.Platform`) since this
   * file is also compiled under the renderer's browser-only tsconfig, which
   * doesn't pull in @types/node's global namespace. */
  platform: string;
  getConfig(): Promise<AppConfig>;
  updateConfig(patch: Partial<AppConfig>): Promise<AppConfig>;
  /** Pushed whenever ANY updateConfig() call anywhere in the renderer
   * settles - each useConfig() call site has its own independent React
   * state, so without this, one component's config write is invisible to
   * every other mounted component's copy until it happens to re-fetch. */
  onConfigChanged(cb: (config: AppConfig) => void): () => void;
  /** Logs in with the web app's email/password and returns a fresh API key -
   * the caller still needs to persist it via updateConfig({ apiKey }), same
   * as if the user had pasted one in manually. Rejects with a plain, UI-safe
   * message on bad credentials/unreachable backend (see main/authApi.ts). */
  loginWithPassword(email: string, password: string): Promise<string>;
  getResolvedTheme(): Promise<ResolvedTheme>;
  onThemeResolved(cb: (resolved: ResolvedTheme) => void): () => void;
  detectLogDirs(): Promise<DetectedLogDir[]>;
  browseForLogDir(): Promise<string | null>;
  browseForArenaAnalyticsFile(): Promise<string | null>;
  getStatus(): Promise<WatcherStatus>;
  getUploads(): Promise<UploadRecord[]>;
  startWatching(): Promise<WatcherStatus>;
  stopWatching(): Promise<WatcherStatus>;
  retryUpload(id: string): Promise<void>;
  onStatus(cb: (status: WatcherStatus) => void): () => void;
  onUploads(cb: (uploads: UploadRecord[]) => void): () => void;

  getClaimStatus(): Promise<ClaimSession | null>;
  startClaim(): Promise<ClaimSession>;
  cancelClaim(): Promise<void>;
  onClaimStatus(cb: (session: ClaimSession | null) => void): () => void;
  listCharacters(): Promise<ClaimedCharacter[]>;
  setActiveCharacter(characterId: string): Promise<void>;
  unclaimCharacter(characterId: string): Promise<void>;

  /** Every one of this user's matches (not just this app session's uploads)
   * — Watcher.tsx's "All matches" view. */
  listMatches(): Promise<MatchSummary[]>;
}
