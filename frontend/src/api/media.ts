import { ApiError, api } from "./client";
import type { Author } from "./posts";
import type { SelfUser } from "../stores/session";

// How a photo entered its owner's gallery: `direct` = uploaded there on
// purpose, `shared` = swept up from a message they sent.
export type MediaSource = "direct" | "shared";
// Who may see it IN THE GALLERY. It says nothing about the message a photo was
// shared into — hiding one here doesn't retract it from that room.
export type MediaVisibility = "members" | "private";

// Where a photo was posted. NULL `origin` on an asset does NOT mean "nowhere" —
// it means the server declined to say, because the viewer isn't in that room.
// Render nothing at all in that case: "hidden" would itself confirm the room
// exists, which is the thing being withheld.
export interface PhotoOrigin {
  room_id: string;
  kind: string;
  label: string | null;
  group_name: string | null;
}

/** How the animated rendition is getting on. Null for anything static, which
 *  is almost every picture. `failed` is every way one can end badly — the
 *  file, the size ceiling, the time budget, a worker that gave up — and is
 *  always retryable, because every wall it hits is a number an operator can
 *  change. No picture is shown for `pending` or `failed`: an unlanded
 *  animation renders as a placeholder and is absent from every gallery. */
export type TranscodeState = "pending" | "ready" | "failed" | null;

export interface MediaAsset {
  id: string;
  kind: string;
  mime: string;
  // Files only: what the uploader called it, and the one address it has. A
  // picture has neither — its addresses are its renditions.
  filename?: string | null;
  url?: string | null;
  byte_size?: number;
  width: number;
  height: number;
  renditions: Record<string, string>; // label -> /media/... URL
  source: MediaSource;
  visibility: MediaVisibility;
  created_at: string | null;
  origin?: PhotoOrigin | null;
  // The filter key this photo sorts under: a room id, `"uploads"` if it was
  // never shared, or null if it came from a room the viewer can't be told
  // about. Distinct from `origin` precisely so those last two aren't confused.
  bucket?: string | null;
  // Who uploaded it. Redundant on a member's own buckets and essential in "In
  // photos", where the pictures belong to other people — carried on every
  // gallery item so a photo is one shape whichever filter produced it.
  owner?: Author | null;
  /** Whether the SOURCE moved. Says nothing about whether we can play it. */
  animated?: boolean;
  transcode_state?: TranscodeState;
}

/** Why an upload did not convert. Owner only, and a separate request for that
 *  reason: a body is rendered once and read by the whole room, so it cannot
 *  carry this. `retryable` is the server's answer, not derived here — it turns
 *  on whether the staged original survived retention, which only the server
 *  knows. */
export interface TranscodeReason {
  id: string;
  state: TranscodeState;
  error: string | null;
  retryable: boolean;
}

// One person in a photo. `can_remove` is the server's answer for THIS viewer:
// the person themselves, the photo's owner, or a moderator. Not derived here —
// three clients deriving one permission rule is how they come to disagree.
export interface PhotoPerson {
  user: Author | null;
  created_at: string | null;
  can_remove: boolean;
}

// Multipart upload — can't go through the JSON client; let the browser set the
// multipart boundary by omitting Content-Type.
//
// `direct` marks a photo the member is putting on their own profile, as opposed
// to one bound for the composer. Omitting it keeps the composer's behaviour:
// the photo stays private until the message lands somewhere community-wide, so
// nothing sent to a DM or a group ever surfaces on a profile by itself.
export async function uploadMedia(
  file: File,
  opts?: { source?: MediaSource; visibility?: MediaVisibility },
): Promise<MediaAsset> {
  const form = new FormData();
  form.append("file", file);
  if (opts?.source) form.append("source", opts.source);
  if (opts?.visibility) form.append("visibility", opts.visibility);
  const res = await fetch("/api/media/upload", {
    method: "POST",
    credentials: "same-origin",
    body: form,
  });
  const text = await res.text();
  const parsed = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, parsed);
  return parsed as MediaAsset;
}

/**
 * Attach a file that isn't a picture.
 *
 * Refusals come back as 400 with a `detail` written for a person ("that kind of
 * file isn't allowed on this instance") — the composer shows it rather than
 * inventing its own wording, so what a member reads is the rule the server
 * actually applied.
 */
export async function uploadFile(file: File): Promise<MediaAsset> {
  const form = new FormData();
  form.append("file", file);
  form.append("kind", "file");
  const res = await fetch("/api/media/upload", {
    method: "POST",
    credentials: "same-origin",
    body: form,
  });
  const text = await res.text();
  const parsed = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, parsed);
  return parsed as MediaAsset;
}

/** "2.4 MB" — a size a person reads, not a byte count. */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  // TB included: the admin storage card reports the whole filesystem the media
  // root sits on, and stopping at GB rendered a 42TB volume as "42897 GB"
  // — technically true and unreadable.
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit++;
  }
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`;
}

/** The rendition at or above `want`, else the largest there is.
 *
 * Renditions larger than the source collapse onto one file, so a small photo
 * may only have a "320" — asking for 1600 has to degrade rather than break. */
export function renditionUrl(asset: MediaAsset, want: number): string {
  const sizes = Object.keys(asset.renditions)
    .map(Number)
    .filter((n) => !Number.isNaN(n))
    .sort((a, b) => a - b);
  const pick = sizes.find((n) => n >= want) ?? sizes[sizes.length - 1];
  return asset.renditions[String(pick)] ?? "";
}

/** Alt text for a photo, shared by the grid and the lightbox.
 *
 * Photos carry no captions, so where it came from and when is the only honest
 * description available — and it beats a screen reader saying "Photo" forty
 * times down a grid. */
export function describePhoto(photo: MediaAsset): string {
  const origin = photo.source === "direct" ? "Uploaded" : "Shared";
  const when = photo.created_at ? new Date(photo.created_at).toLocaleDateString() : "";
  return when ? `${origin} ${when}` : origin;
}

// One filter option. `key` is what to send back as `?bucket=` — always use it
// rather than deriving from `room_id`, which stopped being enough the moment
// there were two reserved words: `uploads` and `tagged` both have a null
// room_id and would collapse into one another.
export interface PhotoBucket {
  key: string;
  room_id: string | null;
  label: string | null;
  group_name: string | null;
  count: number;
}

// The reserved bucket key for photos that were never shared anywhere.
export const UPLOADS = "uploads";
// Photos OTHER people posted that this member is in. The only bucket that isn't
// their own photos, so the owner controls don't apply inside it.
export const TAGGED = "tagged";

export interface PhotoPage {
  items: MediaAsset[];
  next_cursor: string | null;
  // First page only — these don't change as you page through, so later pages
  // send null rather than recounting. Treating null as zero would blank the
  // filter the moment someone loaded more.
  total: number | null;
  buckets: PhotoBucket[] | null;
}

export interface RoomPhotoPage {
  items: (MediaAsset & { owner: Author | null })[];
  next_cursor: string | null;
}

export const photosApi = {
  list: (userId: string, params: { bucket?: string; cursor?: string } = {}) => {
    const q = new URLSearchParams();
    if (params.bucket) q.set("bucket", params.bucket);
    if (params.cursor) q.set("cursor", params.cursor);
    const qs = q.toString();
    return api.get<PhotoPage>(`/api/users/${userId}/photos${qs ? `?${qs}` : ""}`);
  },
  // A channel's own gallery. Per-photo visibility doesn't apply — it governs
  // profile galleries, and everyone in the room already saw these.
  room: (roomId: string, params: { cursor?: string } = {}) => {
    const q = new URLSearchParams();
    if (params.cursor) q.set("cursor", params.cursor);
    const qs = q.toString();
    return api.get<RoomPhotoPage>(`/api/chat/rooms/${roomId}/photos${qs ? `?${qs}` : ""}`);
  },
  setVisibility: (id: string, visibility: MediaVisibility) =>
    api.patch<MediaAsset>(`/api/media/${id}`, { visibility }),
  // Removes the file itself, so anywhere the photo was shared is left with a
  // broken image. Confirm before calling.
  remove: (id: string) => api.delete(`/api/media/${id}`),
};

export const photoPeopleApi = {
  list: (assetId: string) => api.get<{ items: PhotoPerson[] }>(`/api/media/${assetId}/people`),
  // Only people who can already see the photo — the server filters, so a name
  // that isn't offered is one that can't be added. Never fall back to the
  // general member search here: offering the whole directory and failing on
  // submit would report private-room membership one name at a time.
  candidates: (assetId: string, q: string) => {
    const qs = q ? `?q=${encodeURIComponent(q)}` : "";
    return api.get<{ items: Author[] }>(`/api/media/${assetId}/people/candidates${qs}`);
  },
  add: (assetId: string, userId: string) =>
    api.post<PhotoPerson>(`/api/media/${assetId}/people`, { user_id: userId }),
  // Permanent: the server tombstones the entry so it can't be re-added. Say so
  // before calling it.
  remove: (assetId: string, userId: string) =>
    api.delete(`/api/media/${assetId}/people/${userId}`),
};

/** The owner's three questions about a failed upload: why, again, and away.
 *
 * `retry` answers 409 `not_retryable` when the state was never `failed`, and
 * 409 `source_expired` when the original has been swept — a failed transcode
 * keeps its source for a week and no longer than that. Both are worth showing:
 * they explain, rather than leaving a button that quietly does nothing.
 */
export const transcodeApi = {
  /** What went wrong, in the server's own words. Owner only; 404 otherwise. */
  reason: (assetId: string) => api.get<TranscodeReason>(`/api/media/${assetId}/transcode`),
  retry: (assetId: string) => api.post<MediaAsset>(`/api/media/${assetId}/transcode`, {}),
  /** Be rid of it. This DELETES the upload — which it did not used to, back
   *  when a failed animation still showed its still and "dismiss" meant "stop
   *  offering". Nothing is shown for a failed upload now, so leaving the row
   *  behind would leave a blank the member could not act on. */
  discard: (assetId: string) => api.delete<void>(`/api/media/${assetId}/transcode`),
};

// Avatar upload returns the updated self user (avatar_path set).
export async function uploadAvatar(file: File): Promise<SelfUser> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/users/me/avatar", {
    method: "POST",
    credentials: "same-origin",
    body: form,
  });
  const text = await res.text();
  const parsed = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, parsed);
  return parsed as SelfUser;
}
