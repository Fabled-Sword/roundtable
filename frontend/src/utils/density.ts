import type { Post } from "../api/posts";
import { stripHtml } from "./html";

// How much visual weight a thread earns in the stream.
//
// The operator's diagnosis of the old feed: *"the stream was trying too hard to
// not show too much and that's exactly the issue. It should show a lot — the
// improvement is in the tuning of what and how info is shown."* So density is
// the fix, not curation: nothing is hidden or filtered, some things simply take
// less room. A one-line "lol yes" and a pebble with an unfurled preview are not
// the same object and should not occupy the same rectangle.
//
// This lives in one place so every stream that renders posts — the main feed, a
// group feed, a profile — makes the same call.

// Roughly two lines at the feed's width. Past this, a compact row would clip or
// wrap unpredictably, so the post earns full chrome.
const COMPACT_MAX_CHARS = 240;

// A thread counts as live if someone replied this recently. Long enough to
// catch a conversation in progress, short enough that "active now" stays true.
const LIVE_WINDOW_MS = 15 * 60 * 1000;

export type Density = "compact" | "full";

export function postDensity(post: Post): Density {
  // An announcement is meant to carry weight, so it keeps full width.
  //
  // A promotion's body is only its title, so there is no visual payload to
  // weigh here.
  if (post.is_announcement) return "full";
  // A removed post renders an explanatory notice that doesn't fit a row.
  if (post.removed) return "full";
  return stripHtml(post.body_html).length > COMPACT_MAX_CHARS ? "full" : "compact";
}

/** Someone replied to this post recently. A reply moves `last_activity_at`
 *  past the moment the post was made, so a post nobody has answered never
 *  reads as active, however new it is. */
export function isLive(post: Post, now: number = Date.now()): boolean {
  const last = Date.parse(post.last_activity_at);
  if (!Number.isFinite(last) || last <= Date.parse(post.created_at)) return false;
  return now - last < LIVE_WINDOW_MS;
}
