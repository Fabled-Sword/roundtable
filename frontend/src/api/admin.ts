import { api } from "./client";
import type { SuspensionCitation } from "./reports";
import type { Author } from "./posts";
import type { Rule } from "./rules";
import type { HandleChangeRequest } from "./users";
import type { Announcement, AnnouncementDraft } from "./announcements";

export interface AdminReport {
  id: string;
  target_type: "post" | "message";
  target_id: string;
  category: string;
  note: string | null;
  // "withdrawn" is the reporter taking their own report back — not a verdict,
  // and never a status a moderator can set.
  status: "open" | "resolved" | "dismissed" | "withdrawn";
  created_at: string;
  resolved_at: string | null;
  reporter: Author | null;
  resolved_by: Author | null;
  target: { author: Author | null; body_html: string | null; removed: boolean } | null;
  rule: { id: string; title: string } | null;
}

export interface AdminAppeal {
  id: string;
  user_id: string;
  message: string;
  status: "open" | "resolved";
  created_at: string;
  resolved_at: string | null;
  user: Author | null;
  still_suspended: boolean;
  // Both halves of what is being appealed, so the reviewer does not have to go
  // and find the other one.
  suspension_reason: string | null;
  cited: SuspensionCitation | null;
}

export interface AdminUser {
  id: string;
  display_name: string;
  handle: string;
  avatar_path: string | null;
  bio: string | null;
  created_at: string;
  email: string;
  email_verified: boolean;
  is_admin: boolean;
  suspended_at: string | null;
  suspended_until: string | null;
  suspension_reason: string | null;
  suspension_report_id: string | null;
}

/** Whether one member is suspended, for somebody who may act on it.
 *
 * Deliberately narrower than `AdminUser`: the user LIST is admin-only and
 * carries every member's email, so a delegated moderator holding only
 * `moderate_users` reads suspension state through this instead of being handed
 * the directory (privacy is the default).
 */
export interface ModerationState {
  suspended_at: string | null;
  suspended_until: string | null;
  suspension_reason: string | null;
  cited: SuspensionCitation | null;
}

export interface AdminRoom {
  id: string;
  name: string | null;
  auto_join: boolean;
  created_at: string;
  // Where this channel sits in every member's sidebar. The tab lists rooms in
  // this order, which is what makes dragging one of them mean anything.
  position: number;
  // Whether this room's membership is derived. `auto_role_ids` narrows who
  // from — empty means the whole community. A derived room refuses hand-edits,
  // so its member chips and add-member picker are hidden rather than shown and
  // then rejected.
  auto_role_ids: string[];
  // Rides alongside `members` so a derived room can say "Moderator · 6 members"
  // without rendering the list to count it.
  member_count: number;
  members: Author[];
}

export interface AdminBadge {
  id: string;
  key: string;
  name: string;
  description: string;
  icon: string;
  color: string;
  category: string;
  is_auto: boolean;
  awarded_count: number;
  holder_ids: string[];
}

export interface EngagementConfig {
  hot_halflife_days: number;
  member_halflife_days: number;
  weight_reaction: number;
  weight_reply: number;
  given_credit: number;
  engager_factor_min: number;
  engager_factor_max: number;
  hot_taste_min: number;
  early_engager_limit: number;
  taste_threshold: number;
  recompute_interval_minutes: number;
  poll_results_window_hours: number;
  level_thresholds: number[];
  level_growth: number;
  chat_chars_per_point: number;
  // Chat bursts — resonance on a much faster clock than a post's.
  burst_halflife_hours: number;
  burst_min_liveliness: number;
  burst_window_days: number;
  nominate_min_liveliness: number;
  // Session windowing, shared by promotion ranges and burst detection.
  session_min_gap_minutes: number;
  session_max_gap_hours: number;
  session_gap_tempo_multiple: number;
  anchor_weight_reply: number;
  anchor_weight_distinct_replier: number;
  anchor_weight_reaction: number;
  session_weight_participant: number;
  session_weight_reply_link: number;
  session_weight_reaction: number;
  session_weight_message: number;
  // "What you missed" ranking.
  missed_floor: number;
  rank_weight_hot: number;
  rank_weight_liveliness: number;
  rank_weight_room_affinity: number;
  rank_weight_tag_affinity: number;
  // Stream ordering — how far resonance can move a thread forward.
  feed_boost_hours_per_point: number;
  feed_boost_max_hours: number;
  // Highlights — the human path into the review surface.
  highlight_lifetime_days: number;
  highlight_max_active: number;
  /** Days since a member last showed up before the Insights tab reports
   *  them as drifting. A knob because there is no right constant: three
   *  weeks is a long silence in a chatty community and an ordinary gap in
   *  a slow one. */
  quiet_after_days: number;
  /** How long a streak had to reach before its ending is worth telling
   *  an owner about. A sporadic visitor breaking a two-day run is noise. */
  streak_worth_noting: number;
}

/** A background job that exhausted its retries. It is KEPT rather than deleted
 *  so its error can be read here once the failure is permanent. */
export interface DeadJob {
  id: string;
  kind: string;
  target_type: string;
  target_id: string;
  attempts: number;
  died_at: string | null;
  last_error: string | null;
}

export interface DeadJobPage {
  items: DeadJob[];
  /** Every dead job, not just the listed ones — "showing 50 of 3,140" is the
   *  finding, and the list is only the evidence for it. */
  total: number;
}

/** One recurring sweep, and whether it is actually happening. The counterpart
 *  to DeadJob for work that is scheduled rather than queued: a failed job
 *  leaves a row to read, and so does each run of a sweep. */
export interface SweepRun {
  name: string;
  label: string;
  /** Null means this sweep has never run at all — which is a real state on a
   *  fresh instance and NOT reported as a fault. */
  last_run_at: string | null;
  ok: boolean | null;
  last_error: string | null;
  /** When it last SUCCEEDED. The distance from last_run_at is the severity:
   *  "failed last night" and "has not worked since July" are both ok: false. */
  last_ok_at: string | null;
  /** Late against its OWN recorded cadence, so the nightly pair and the
   *  admin-tunable engagement recompute are each judged against what they
   *  promised. This is the only signal for a scheduler that died outright —
   *  nothing throws when nothing runs. */
  overdue: boolean;
}

export interface SweepStatus {
  items: SweepRun[];
  /** Server-side verdict, so the card and the API agree on what "fine" means. */
  healthy: boolean;
}

export type RegistrationMode = "invite" | "open" | "closed";

/** GET /api/admin/insights — whether the community is alive, and whether the
 *  thing that makes this product different is being used.
 *
 *  Every figure carries its `_prior` counterpart from the window before, so the
 *  UI can show a direction. A bare count answers "how many"; the question an
 *  owner is actually asking is "is this going up". */
export interface CommunityInsights {
  window_days: number;
  generated_at: string;
  members: {
    total: number;
    /** Members who SHOWED UP in the window. Presence, not output — visiting is
     *  enough, because that is what `last_active_on` records. */
    active: number;
    active_prior: number;
    joined: number;
    joined_prior: number;
  };
  messages: { count: number; count_prior: number };
  /** The funnel: `bursts` is what the engine judged worth keeping, `promoted`
   *  is what somebody actually kept. Deliberately NOT a server-computed rate —
   *  zero bursts has no meaningful ratio, and a 0.0 would read as "you promote
   *  nothing" when the truth is "there was nothing to promote yet". */
  promotions: { bursts: number; promoted: number };
  drifting: Drifting;
}

/** One member who has stopped showing up. ABSENCE ONLY — there is deliberately
 *  no measure of what they contributed, here or on the wire. */
export interface DriftingMember {
  id: string;
  display_name: string;
  handle: string;
  avatar_path: string | null;
  last_active_on: string;
  days_away: number;
  /** The streak they were on when they stopped, when it was long enough to
   *  mean something. Null = they were never a regular, which is a different
   *  conversation from "they were, and they are not now". */
  streak_lost: number | null;
  /** True once they are past the quiet window. False means they are here for
   *  the other reason: a real streak that has just ended. */
  quiet: boolean;
}

/** A community room nobody is keeping up with. */
export interface UnreadRoom {
  id: string;
  name: string;
  members: number;
  /** Members who have not read the newest message. Never-read counts. */
  behind: number;
  last_message_at: string | null;
  /** Null when the room has never had a message at all. */
  silent_days: number | null;
}

export interface Drifting {
  /** Travels with the answer so the UI can say what "quiet" currently means
   *  rather than hardcoding a number the operator may have changed. */
  quiet_after_days: number;
  streak_worth_noting: number;
  members: DriftingMember[];
  /** Counted, not named: accounts made and never used are almost always an
   *  invite that did not land — a different thing from people who left. */
  never_seen: number;
  rooms: UnreadRoom[];
}

export interface StorageUsage {
  media_root: string;
  measured_at: string;
  total_bytes: number;
  total_files: number;
  by_kind: { kind: string; assets: number; bytes: number }[];
  /** Bytes on disk no asset's renditions account for — a different leak from
   *  rows nothing references, and one no amount of database tidying reclaims. */
  untracked_bytes: number;
  untracked_files: number;
  /** Null when the media root cannot be stat'd; the per-kind figures still hold. */
  disk: { total_bytes: number; free_bytes: number } | null;
}

// Shape returned by GET /api/admin/settings — secrets are masked to *_set flags.
export interface AdminSettings {
  registration_mode: RegistrationMode;
  members_can_invite: boolean;
  group_creation: "off" | "open" | "approval";
  group_max_channels: number;
  notification_retention_days: number; // 0 = keep forever
  // The internal log's two bounds. Days is the policy an operator reasons
  // about; rows is the ceiling that keeps a bad hour from outweighing a quiet
  // month. 0 days = keep until the row cap alone decides.
  log_retention_days: number;
  log_max_rows: number;
  // Off, only failed and slow requests are recorded. On, every request is —
  // for while somebody is actively chasing something, not for always.
  log_capture_all_requests: boolean;
  // What members may attach beyond pictures, and how big. Blank list = the
  // shipped default; the executable denylist is not the operator's to change.
  attachment_extensions: string | null;
  attachment_max_mb: number;
  trusted_proxy_hops: number; // reverse proxies between clients and the app
  csp_enforce: boolean; // the content policy enforced rather than only reported
  hsts_enabled: boolean; // Strict-Transport-Security, sent only over HTTPS
  // How full the disk has to be before the storage card warns. 0 = never warn.
  storage_warn_percent: number;
  // How long an unclaimed file under the media root survives. 0 = never delete.
  media_orphan_days: number;
  // The animated ceiling. Width in pixels; the budget is total output pixels
  // (frames x width x height) in MEGApixels, because 40 is a number an operator
  // can reason about and 40000000 is a row of zeroes they will miscount.
  animated_max_width: number;
  animated_budget_mp: number;
  animated_timeout_seconds: number;
  welcome_intro: string | null;
  gold_stars_enabled: boolean;
  gold_stars_per_week: number;
  voice_enabled: boolean;
  // Raw toggles, NOT ANDed with voice_enabled the way the public config is:
  // an operator setting video up before switching voice on must see what
  // they set.
  video_enabled: boolean;
  screenshare_enabled: boolean;
  video_max_participants: number;
  screenshare_max_viewers: number;
  voice_stun_urls: string;
  voice_turn_url: string;
  voice_turn_realm: string;
  voice_turn_secret_set: boolean;
  smtp_host: string;
  smtp_port: number;
  smtp_username: string;
  smtp_from: string;
  smtp_use_tls: boolean;
  smtp_password_set: boolean;
  site_name: string;
  brand_accent: string; // "" = use theme default
  brand_secondary: string;
}

// One configured OIDC login provider (GET /api/admin/auth-providers). The
// client secret is masked to a *_set flag and never returned.
/** Admin → Settings → Patreon tiers (patreon/routes.py). */
export interface PatreonTierMap {
  tier_id: string;
  title: string;
  amount_cents: number;
  group_id: string | null;
  role_id: string | null;
}

export interface PatreonState {
  // The Patreon sign-in provider the campaign connects through; null until
  // one is added under External login providers.
  provider_slug: string | null;
  campaign: {
    name: string;
    last_synced_at: string | null;
    last_error: string | null;
    patron_count: number | null;
    linked_count: number | null;
  } | null;
  tiers: PatreonTierMap[];
  spaces: { id: string; name: string }[];
  roles: { id: string; name: string }[];
}

export interface AuthProvider {
  id: string;
  // "oidc" (issuer discovery) or a plain-OAuth2 adapter the server knows by
  // name, such as "patreon" (auth/oauth2.py); an adapter's issuer is fixed.
  kind: string;
  slug: string;
  display_name: string;
  issuer: string;
  client_id: string;
  client_secret_set: boolean;
  scopes: string;
  enabled: boolean;
  sort_index: number;
}

// Create/patch payload — client_secret is write-only (omit/blank leaves it
// unchanged on patch). slug is only honored on create (immutable after).
export interface AuthProviderPatch {
  kind?: string; // honored on create only
  slug?: string;
  display_name?: string;
  issuer?: string;
  client_id?: string;
  client_secret?: string;
  scopes?: string;
  enabled?: boolean;
  sort_index?: number;
}

// PATCH payload — write-only secret fields (omit/blank to leave unchanged).
/** One line of the internal log.
 *
 *  The request fields are all nullable because two different kinds of row share
 *  this table: something the code logged, which has a logger and a message and
 *  nothing else, and a request that failed or was slow, which has the method,
 *  path, status and timing but no traceback unless it raised.
 */
export interface LogRecord {
  id: string;
  at: string;
  level: "debug" | "info" | "warning" | "error" | "critical";
  logger: string;
  message: string;
  exc_text: string | null;
  method: string | null;
  path: string | null;
  status: number | null;
  duration_ms: number | null;
  user_id: string | null;
  ip: string | null;
}

export interface LogPage {
  items: LogRecord[];
  next_cursor: string | null;
  /** Per-level totals for the search WITHOUT its level choice — so the badges
   *  say how many errors are in what you are looking at, not how many are in
   *  the level you already picked. Only sent on the first page. */
  counts: Record<LogRecord["level"], number> | null;
  /** Filters that were asked for and could not be understood. The server is
   *  deliberately lenient — a half-typed date shows the log rather than an
   *  error — so this is the only thing standing between that leniency and a
   *  filter that silently matched everything. */
  ignored: string[];
  /** The writer's own health. A full queue drops records, and a quiet log has
   *  to be tellable from a log that stopped being written. */
  dropped: number;
  queued: number;
}

export interface LogFilters {
  level?: string;
  logger?: string;
  q?: string;
  path?: string;
  status?: string;
  user?: string;
  since?: string;
  until?: string;
  cursor?: string;
}

export interface SettingsPatch {
  registration_mode?: RegistrationMode;
  members_can_invite?: boolean;
  group_creation?: "off" | "open" | "approval";
  group_max_channels?: number;
  notification_retention_days?: number;
  log_retention_days?: number;
  log_max_rows?: number;
  log_capture_all_requests?: boolean;
  attachment_extensions?: string;
  attachment_max_mb?: number;
  trusted_proxy_hops?: number;
  csp_enforce?: boolean;
  hsts_enabled?: boolean;
  storage_warn_percent?: number;
  media_orphan_days?: number;
  animated_max_width?: number;
  animated_budget_mp?: number;
  animated_timeout_seconds?: number;
  welcome_intro?: string;
  gold_stars_enabled?: boolean;
  gold_stars_per_week?: number;
  voice_enabled?: boolean;
  video_enabled?: boolean;
  screenshare_enabled?: boolean;
  video_max_participants?: number;
  screenshare_max_viewers?: number;
  voice_stun_urls?: string;
  voice_turn_url?: string;
  voice_turn_realm?: string;
  voice_turn_secret?: string;
  smtp_host?: string;
  smtp_port?: number;
  smtp_username?: string;
  smtp_password?: string;
  smtp_from?: string;
  smtp_use_tls?: boolean;
  // Blank is NOT "reset to default" here, unlike the colours — the server
  // returns site_name_required rather than silently renaming the community.
  site_name?: string;
  brand_accent?: string; // "" clears (reset to default)
  brand_secondary?: string;
}

export const adminApi = {
  // Users
  users: (q?: string) =>
    api.get<{ items: AdminUser[] }>(`/api/admin/users${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  // reportId is optional on purpose: an uncited suspension is allowed and made
  // visible rather than refused. See SuspendDialog for what the moderator is
  // told when they are about to make one.
  suspend: (id: string, reason: string, days?: number, reportId?: string | null) =>
    api.post<AdminUser>(`/api/admin/users/${id}/suspend`, {
      reason,
      days: days ?? null,
      report_id: reportId ?? null,
    }),
  // 403 for anyone without `moderate_users` — the caller checks the capability
  // before asking, so a refusal here means the grant changed under them.
  moderation: (id: string) => api.get<ModerationState>(`/api/admin/users/${id}/moderation`),
  unsuspend: (id: string) => api.post<AdminUser>(`/api/admin/users/${id}/unsuspend`),
  promote: (id: string) => api.post<AdminUser>(`/api/admin/users/${id}/promote`),
  demote: (id: string) => api.post<AdminUser>(`/api/admin/users/${id}/demote`),

  // Content hard-delete
  deletePost: (id: string) => api.delete(`/api/admin/posts/${id}`),
  deleteMessage: (id: string) => api.delete(`/api/admin/messages/${id}`),

  // Reports queue
  reports: (status = "open") => api.get<{ items: AdminReport[] }>(`/api/admin/reports?status=${status}`),
  resolveReport: (id: string, status: "resolved" | "dismissed" | "open") =>
    api.patch<AdminReport>(`/api/admin/reports/${id}`, { status }),

  // Appeals queue
  appeals: (status = "open") => api.get<{ items: AdminAppeal[] }>(`/api/admin/appeals?status=${status}`),
  resolveAppeal: (id: string) => api.patch(`/api/admin/appeals/${id}`, { status: "resolved" }),

  // Handle-change requests queue
  handleRequests: (status = "pending") =>
    api.get<{ items: HandleChangeRequest[] }>(`/api/admin/handle-requests?status=${status}`),
  approveHandleRequest: (id: string) =>
    api.post<HandleChangeRequest>(`/api/admin/handle-requests/${id}/approve`),
  rejectHandleRequest: (id: string, note?: string) =>
    api.post<HandleChangeRequest>(`/api/admin/handle-requests/${id}/reject`, { note }),

  // Service announcements — the operator's own voice, for a window of time.
  // Everything here, past and future: an operator who cannot see a scheduled or
  // finished announcement has no way to answer "why can nobody see mine".
  announcements: () => api.get<{ items: Announcement[] }>("/api/admin/announcements"),
  createAnnouncement: (draft: AnnouncementDraft) =>
    api.post<Announcement>("/api/admin/announcements", draft),
  updateAnnouncement: (id: string, draft: Partial<AnnouncementDraft>) =>
    api.patch<Announcement>(`/api/admin/announcements/${id}`, draft),
  deleteAnnouncement: (id: string) => api.delete(`/api/admin/announcements/${id}`),

  // Standing rooms
  rooms: () => api.get<{ items: AdminRoom[] }>("/api/admin/rooms"),
  // The audience rides along with creation rather than following in a PATCH:
  // create-then-restrict leaves a window where a room meant for a few people
  // sits in everyone's rail. Defaults to everyone, which is what the server
  // assumes when `auto_join` is omitted.
  createRoom: (name: string, memberIds: string[], autoJoin = true, roleIds: string[] = []) =>
    api.post<AdminRoom>("/api/admin/rooms", {
      name,
      member_ids: memberIds,
      auto_join: autoJoin,
      auto_role_ids: roleIds,
    }),
  renameRoom: (id: string, name: string) =>
    api.patch<AdminRoom>(`/api/admin/rooms/${id}`, { name }),
  // Both halves of the audience in one call. Sent together because they are one
  // decision — turning the audience off while roles are still set is a state the
  // server refuses, and it should never have to.
  setRoomAudience: (id: string, autoJoin: boolean, roleIds: string[] = []) =>
    api.patch<AdminRoom>(`/api/admin/rooms/${id}`, {
      auto_join: autoJoin,
      auto_role_ids: autoJoin ? roleIds : [],
    }),
  deleteRoom: (id: string) => api.delete(`/api/admin/rooms/${id}`),
  // The whole list, not one room and an index. Two admins dragging at once with
  // per-room writes settle on an order neither of them chose. Main-space rooms
  // only — a space's channels are ordered from inside the space.
  reorderRooms: (roomIds: string[]) =>
    api.patch<{ items: AdminRoom[] }>("/api/admin/rooms/order", { room_ids: roomIds }),
  addMember: (roomId: string, userId: string) =>
    api.post<AdminRoom>(`/api/admin/rooms/${roomId}/members`, { user_id: userId }),
  removeMember: (roomId: string, userId: string) =>
    api.delete<AdminRoom>(`/api/admin/rooms/${roomId}/members/${userId}`),

  // Community rules
  rules: () => api.get<{ items: Rule[] }>("/api/admin/rules"),
  createRule: (title: string, body: string, highlighted: boolean) =>
    api.post<Rule>("/api/admin/rules", { title, body, highlighted }),
  updateRule: (id: string, patch: { title?: string; body?: string; position?: number; highlighted?: boolean }) =>
    api.patch<Rule>(`/api/admin/rules/${id}`, patch),
  deleteRule: (id: string) => api.delete(`/api/admin/rules/${id}`),

  // Badges (catalog + manual awards)
  badges: () => api.get<{ items: AdminBadge[] }>("/api/admin/badges"),
  createBadge: (b: { name: string; description?: string; icon?: string; color?: string }) =>
    api.post<AdminBadge>("/api/admin/badges", b),
  updateBadge: (id: string, patch: { name?: string; description?: string; icon?: string; color?: string }) =>
    api.patch<AdminBadge>(`/api/admin/badges/${id}`, patch),
  deleteBadge: (id: string) => api.delete(`/api/admin/badges/${id}`),
  awardBadge: (id: string, userId: string) =>
    api.post(`/api/admin/badges/${id}/award`, { user_id: userId }),
  revokeBadge: (id: string, userId: string) => api.delete(`/api/admin/badges/${id}/award/${userId}`),

  // Engagement engine tuning
  engagement: () => api.get<EngagementConfig>("/api/admin/engagement"),
  updateEngagement: (patch: Partial<EngagementConfig>) =>
    api.patch<EngagementConfig>("/api/admin/engagement", patch),

  // What the media directory is holding. Nothing reaps images, so this only
  // ever grows — and because files are served by path, nothing gets slower as
  // it does. The failure mode is a full disk arriving without warning; this is
  // the warning.
  // Is anyone here besides me, and are conversations actually being kept. The
  // second question is the one no other product can answer, because promotion
  // is the only way into the stream.
  insights: (days?: number) =>
    api.get<CommunityInsights>(`/api/admin/insights${days ? `?days=${days}` : ""}`),

  storage: () => api.get<StorageUsage>("/api/admin/storage"),
  deadJobs: () => api.get<DeadJobPage>("/api/admin/jobs/dead"),
  // The scheduled half of the same question. Queued work that failed is above;
  // this is work that was supposed to happen on a cadence and may simply have
  // stopped, which throws nothing and so has no other way to be noticed.
  sweeps: () => api.get<SweepStatus>("/api/admin/sweeps"),

  // Site settings
  // Every value is encoded: an aware timestamp carries a `+`, which a query
  // string reads as a space, and an unencoded `since` reaches the server
  // unparseable — where it is reported in `ignored` rather than silently
  // matching everything, but it still would not have filtered.
  logs: (f: LogFilters = {}) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(f)) if (v) qs.set(k, v);
    const query = qs.toString();
    return api.get<LogPage>(`/api/admin/logs${query ? `?${query}` : ""}`);
  },

  settings: () => api.get<AdminSettings>("/api/admin/settings"),
  updateSettings: (patch: SettingsPatch) => api.patch<AdminSettings>("/api/admin/settings", patch),
  testEmail: (to?: string) =>
    api.post<{ status: string; to: string }>("/api/admin/settings/test-email", to ? { to } : {}),

  // Auth providers (OIDC SSO login registry)
  authProviders: () => api.get<{ items: AuthProvider[] }>("/api/admin/auth-providers"),
  createAuthProvider: (p: AuthProviderPatch) => api.post<AuthProvider>("/api/admin/auth-providers", p),
  updateAuthProvider: (id: string, patch: AuthProviderPatch) =>
    api.patch<AuthProvider>(`/api/admin/auth-providers/${id}`, patch),
  deleteAuthProvider: (id: string) => api.delete(`/api/admin/auth-providers/${id}`),
  patreon: () => api.get<PatreonState>("/api/admin/patreon"),
  mapPatreonTier: (tierId: string, patch: { group_id?: string | null; role_id?: string | null }) =>
    api.patch<PatreonTierMap>(`/api/admin/patreon/tiers/${encodeURIComponent(tierId)}`, patch),
  syncPatreon: () => api.post<PatreonState>("/api/admin/patreon/sync", {}),
  disconnectPatreon: () => api.delete<PatreonState>("/api/admin/patreon"),
};
