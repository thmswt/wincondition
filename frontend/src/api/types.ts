// Types mirroring the ARF document (analyzer/arf.py) and the backend's sectioned
// views. ARF is a versioned, evolving contract, so deeply nested coaching/stats
// blocks are kept loose (Record/unknown) on purpose — we pin the shapes the UI
// actually binds to and let the rest pass through. Read `version` and degrade
// gracefully rather than assuming every field exists.

export type Team = "friendly" | "enemy";

export interface Player {
  guid: string;
  name: string;
  class: string | null;
  /** Spec id (e.g. "restoration"), best-effort inferred from spec-signature
   * casts/auras (ARF >= 1.8). Null if no signal fired or the class is unknown. */
  spec: string | null;
  /** "Alliance" | "Horde" (ARF >= 1.9, from the optional ArenaAnalytics addon
   * source — not derivable from the combat log). Null unless configured and
   * this match correlates confidently. */
  faction: string | null;
  /** e.g. "Night Elf" (ARF >= 1.9, same ArenaAnalytics source as faction). */
  race: string | null;
  team: Team;
  diedAt: number | null;
  /** Voluntary arena departure - /afk or the minimap leave button (ARF >= 1.5). */
  leftAt: number | null;
  /** Realm, parsed off the log's "Name-Realm[-Region]" (ARF >= 1.7). Null for
   * same-realm arenas, where the log carries no realm suffix at all. */
  server: string | null;
}

/** ArenaAnalytics-derived match fields (ARF >= 1.9) shared by MatchMetadata
 * and MatchSummary — all null unless WINCONDITION_ARENA_ANALYTICS_PATH is
 * configured and this match correlates confidently against a recorded
 * addon entry (see analyzer/arena_analytics.py). */
interface ArenaAnalyticsFields {
  /** "rated" | "skirmish" | "wargame" */
  matchType: string | null;
  mmr: number | null;
  enemyMmr: number | null;
  /** Personal ladder rating after this match. */
  rating: number | null;
  ratingDelta: number | null;
}

export interface MatchMetadata extends ArenaAnalyticsFields {
  map: string;
  /** Match date as ISO "YYYY-MM-DD" (ARF >= 1.1; null if the log had no events). */
  date: string | null;
  /** Local start time as "HH:MM" (ARF >= 1.1). */
  time: string | null;
  duration: number;
  friendlyComp: string;
  enemyComp: string;
  winner: string;
  bracket: string;
  players: Player[];
}

/** Lightweight summary from GET /matches (list views). */
export interface MatchSummary extends ArenaAnalyticsFields {
  id: string;
  version: string;
  map: string;
  date: string | null;
  time: string | null;
  duration: number;
  bracket: string;
  friendlyComp: string;
  enemyComp: string;
  winner: string;
  players: Player[];
  mistakeCount: number;
  /** Marked for later review (user annotation, not ARF data). */
  flagged: boolean;
  /** Free-text coaching notes (user annotation, not ARF data). */
  notes: string;
}

/** Aggregate stats from GET /dashboard — computed server-side (a live SQL
 * aggregate on Postgres, a full scan on the file backend), not derived from
 * a full match list on the client. */
export interface DashboardStats {
  total: number;
  wins: number;
  losses: number;
  unknown: number;
  /** 0..1 (friendly wins / total); 0 when there are no matches. */
  winRate: number;
  avgMistakes: number;
}

/** A match's user annotation — mark-for-review flag + free-text notes.
 * Not part of the ARF document; edited via PATCH /matches/{id}. */
export interface MatchAnnotation {
  flagged: boolean;
  notes: string;
}

export interface SnapshotPlayer {
  hp: number;
  alive: boolean;
  buffs: string[];
  debuffs: string[];
  manaPct: number;
  /** Resource type for the bar: "mana" | "rage" | "energy" (ARF >= 1.3). */
  powerType?: string;
  pos: [number, number];
  /** Current stack count for auras above 1 stack, e.g. Lifebloom -> 3. */
  stacks?: Record<string, number>;
}

export interface StateSnapshot {
  t: number;
  players: Record<string, SnapshotPlayer>;
}

export interface ArenaEvent {
  type: string;
  t: number;
  clock: string;
  player?: string;
  team?: Team;
  spell?: string;
  spellId?: number;
  [key: string]: unknown;
}

export interface Mistake {
  category: string;
  title: string;
  t: number;
  clock: string;
  severity: "high" | "medium" | "low" | string;
  confidence: number;
  player: string;
  reason: string;
  evidence: Array<Record<string, unknown>>;
}

/** One player spell cast (ARF >= 1.2 castTimeline). */
export interface CastEvent {
  t: number;
  clock: string;
  player: string;
  team: Team;
  spell: string;
  spellId: number | null;
  /** Cast target's short name, when resolvable (ARF >= 1.4). */
  target?: string;
}

/** GET /matches/{id}/replay */
export interface ReplayPayload {
  version: string;
  metadata: MatchMetadata;
  stateSnapshots: StateSnapshot[];
  arenaEvents: ArenaEvent[];
  castTimeline: CastEvent[];
  cooldownTimeline: Array<Record<string, unknown>>;
  purgeTimeline: Array<Record<string, unknown>>;
}

/** A generated coaching report (Markdown text + provenance). */
export interface CoachingReport {
  text: string;
  model: string;
  provider: string;
  generatedAt: string;
}

/** GET /matches/{id}/coaching */
export interface CoachingPayload {
  matchId: string;
  context: Record<string, unknown>;
  prompt: string | null;
  matchupKnowledge: unknown;
  report: CoachingReport | null;
  generated: boolean;
  /** Whether the backend can reach an LLM (gates the Generate button). */
  llmAvailable: boolean;
  model: string;
}

/** One retrieved kb_documents row backing a Coach Chat reply (backend/app/rag.py). */
export interface ChatSource {
  /** kb_documents.id — links back to the source (e.g. /brain/matchups/{id}
   * for a matchup_guide) via sourceHref() in Chat.tsx. */
  id: number;
  docType: string;
  title: string | null;
  content: string;
  bracket: string | null;
  friendlyComp: string | null;
  enemyComp: string | null;
  /** doc_type-specific structured fields (e.g. {class, spec} for a
   * class_guide) — see backend/app/rag.py's SELECT. */
  metadata: Record<string, unknown> | null;
  distance: number;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  /** Retrieved knowledge used for this reply — assistant messages only. */
  sources: ChatSource[] | null;
  /** Replay timestamp (ARF seconds) this question was asked from, if any —
   * user messages only; null for a regular whole-match question. */
  atSeconds: number | null;
  createdAt: string;
}

/** GET /matches/{id}/chat */
export interface ChatHistory {
  /** False when RAG isn't configured (needs WINCONDITION_STORAGE=postgres +
   * VOYAGE_API_KEY) — gates the chat UI the same way llmAvailable gates the
   * coaching-report button. */
  available: boolean;
  messages: ChatMessage[];
}

/** POST /matches/{id}/chat response */
export interface ChatReply {
  matchId: string;
  reply: ChatMessage;
  sources: ChatSource[];
}

export interface ArfDocument {
  version: string;
  metadata: MatchMetadata;
  stateSnapshots: StateSnapshot[];
  arenaEvents: ArenaEvent[];
  mistakes: Mistake[];
  statistics: Record<string, unknown>;
  coachingContext: Record<string, unknown>;
  /** User annotation merged in at the API boundary — not raw ARF data. */
  annotation: MatchAnnotation;
}

/** GET /client/latest-version — passive update-check target for the desktop
 * client and the landing page's download button; reflects the actual latest
 * tagged GitHub Release (see backend/app/routers/client.py). */
export interface ClientLatestVersion {
  version: string;
  downloadUrl: string;
}

/** GET /health — liveness + where the backend is reading data from. */
export interface HealthStatus {
  status: string;
  version: string;
  outDir: string;
  spellsDb: boolean;
  classesDb: boolean;
  /** False when WINCONDITION_STORAGE=postgres - the watcher tails a
   * server-local filesystem path, so hosted/multi-tenant deployment doesn't
   * mount /watcher/* at all (see backend/app/main.py). The frontend should
   * hide/disable watcher UI rather than poll a route that 404s. */
  watcherEnabled: boolean;
}

/** GET /watcher/status — live combat-log watcher state for the UI badge. */
export interface WatcherStatus {
  state: "offline" | "online" | "recording";
  running: boolean;
  logDir: string;
  logFile: string | null;
  currentMatch: { map: string; startedAt: string | null } | null;
  lastMatch: { id: string; map: string; ingestedAt: string } | null;
  matchesIngested: number;
  error: string | null;
  message: string | null;
}

/** A matchup guide in the Brain (Phase 2 knowledge base). */
export interface MatchupGuide {
  id: string;
  bracket: string;
  friendlyComp: string;
  enemyComp: string;
  title: string;
  difficulty: string;
  winCondition: string;
  killOrder: string[];
  dangers: string[];
  opener: string[];
  notes: string[];
  updatedAt: string | null;
}

/** Editable fields when creating/updating a guide. */
export type MatchupGuideInput = Omit<MatchupGuide, "id" | "updatedAt">;

/** One row of a tier list (GET /comps). */
export interface CompTierEntry {
  comp: string;
  classes: string[];
  specs: string[];
  specLabel: string;
  tier: string;
  rank: number;
  /** Verified community name (e.g. "Double Rogue", "Shatterplay"); absent for
   * most rows, which just go by their letter code (e.g. "RMP", "WLD"). */
  nickname?: string | null;
  /** One-sentence win condition. */
  description: string;
  /** 1-2 short archetype tags, e.g. ["Attrition"]. */
  tags: string[];
  /** Present only when the request included a `player` who was found in match history. */
  wins?: number;
  losses?: number;
}

/** GET /comps?bracket=&player= */
export interface CompTierList {
  bracket: string;
  scope: string;
  playerFound: boolean;
  playerClass: string | null;
  entries: CompTierEntry[];
}

/** One entry of GET /brain/classes — a class with its available spec guides. */
export interface ClassGuideSummary {
  class: string;
  specs: Array<{ spec: string; title: string }>;
}

export interface ClassGuideFact {
  label: string;
  value: string;
}

/** A bullet point split into an optional bold lead + the rest of the sentence. */
export interface ClassGuideBullet {
  lead: string | null;
  detail: string;
}

export interface ClassGuideAbilityGroup {
  category: string;
  abilities: string[];
}

export interface ClassGuideTier {
  tier: string;
  comps: string[];
}

export interface ClassGuideBracket {
  bracket: string;
  tiers: ClassGuideTier[];
}

/** GET /brain/classes/{cls}/{spec} — a parsed db/files/guides/*.md guide. */
export interface ClassGuide {
  class: string;
  spec: string;
  title: string;
  sourceUrl: string | null;
  sourceNote: string;
  metaPosition: { facts: ClassGuideFact[]; summary: string };
  strengths: ClassGuideBullet[];
  weaknesses: ClassGuideBullet[];
  abilities: ClassGuideAbilityGroup[];
  statPriority: { priority: string; notes: ClassGuideBullet[] };
  raceChoice: ClassGuideBullet[];
  tierList: ClassGuideBracket[];
  furtherReading: { heading: string; text: string };
}

/** One block of a parsed Arena Principles section — a bullet list or a prose
 * paragraph (may contain **bold** spans, rendered inline by the UI). */
export type ArenaPrincipleBlock =
  | { type: "bullets"; items: string[] }
  | { type: "prose"; text: string };

export interface ArenaPrincipleEntry {
  number: number;
  title: string;
  heading: string;
  blocks: ArenaPrincipleBlock[];
}

/** GET /brain/principles — db/files/principles/arena_principles.md, parsed. */
export interface ArenaPrinciplesDoc {
  title: string;
  intro: ArenaPrincipleBlock[];
  principles: ArenaPrincipleEntry[];
}

/** One entry of the Common Mistakes taxonomy — a single named mistake type
 * (not a match's own detected mistake, see `Mistake` above). */
export interface MistakeEntry {
  category: string;
  categoryNumber: number;
  title: string;
  severity: string | null;
  description: string | null;
  examples: string[];
  principles: string[];
  indicators: string[];
}

export interface MistakeCategory {
  number: number;
  name: string;
  mistakes: MistakeEntry[];
}

/** GET /brain/mistakes — db/files/mistakes/mistakes.md, parsed. */
export interface MistakeTaxonomyDoc {
  title: string;
  intro: ArenaPrincipleBlock[];
  categories: MistakeCategory[];
}

export interface SpellRecord {
  spellID?: number | null;
  name?: string;
  icon?: string | null;
  school?: string | null;
  castTime?: number | null;
  cooldown?: number | null;
  range?: number | null;
  duration?: number | null;
  cost?: string | null;
  description?: string | null;
  class?: string | null;
  spec?: string | null;
  cc?: boolean;
  ccKind?: string | null;
  drCategory?: string | null;
  dispelType?: string | null;
  trinket?: boolean;
  [key: string]: unknown;
}

/** Client-side indexes over the spell DB for icon/tooltip resolution. */
export interface SpellIndex {
  byId: Map<number, SpellRecord>;
  byName: Map<string, SpellRecord>;
}

// --- auth (GET /auth/me, POST /auth/signup|login, /auth/api-keys) --------

export type Role = "admin" | "member";

export interface AuthUser {
  id: string;
  email: string;
  /** Optional, cosmetic nickname only - not tied to any WoW character (see
   * GET /characters for that: a real, claimed-character-backed identity). */
  displayName: string | null;
  /** Groundwork for a future permission system - only gates the /admin area
   * today, nothing else checks it yet. */
  role: Role;
}

export interface ApiKeySummary {
  id: string;
  label: string | null;
  /** First ~12 chars, safe to display - never enough to brute-force. */
  keyPrefix: string;
  createdAt: string;
  lastUsedAt: string | null;
  /** Soft-revoke timestamp; null means still active. */
  revokedAt: string | null;
}

/** POST /auth/api-keys response — the raw key is present only here, once. */
export interface ApiKeyCreated extends ApiKeySummary {
  key: string;
}

// --- admin (GET/POST/DELETE /admin/invites, GET/PATCH /admin/users) -------

export type InviteStatus = "pending" | "redeemed" | "expired" | "revoked";

export interface InviteSummary {
  id: string;
  email: string;
  role: Role;
  tokenPrefix: string;
  status: InviteStatus;
  createdByEmail: string | null;
  createdAt: string;
  expiresAt: string;
  redeemedAt: string | null;
  redeemedByEmail: string | null;
  revokedAt: string | null;
}

/** POST /admin/invites response — the raw token is present only here, once;
 * the frontend builds the actual shareable signup link from it. */
export interface InviteCreated extends InviteSummary {
  token: string;
}

export interface AdminUserSummary {
  id: string;
  email: string;
  displayName: string | null;
  role: Role;
  isActive: boolean;
  createdAt: string;
}

// --- characters (GET/POST /characters*) -----------------------------------

/** A character claimed via the desktop watcher client (backend/app/routers/
 * characters.py) - real, GUID-backed ownership, not a typed-in name. */
export interface ClaimedCharacter {
  id: string;
  guid: string;
  name: string;
  class: string | null;
  /** Raw "Realm-REGION" form (e.g. "Thunderstrike-EU") - null until at
   * least one of this character's matches has been ingested. */
  realm: string | null;
  claimedAt: string;
  isActive: boolean;
}
