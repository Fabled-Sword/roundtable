import { api, withCursor } from "./client";
// Type-only, so the posts <-> chat cycle is erased at compile time. A promotion
// card renders real chat messages, hence the shared shape.
import type { ChatMessage } from "./chat";
import type { GoldStarHand } from "../utils/goldStar";

export interface Author {
  id: string;
  display_name: string;
  handle: string;
  avatar_path: string | null;
  bio: string | null;
  status_text: string | null;
  created_at: string;
}

export interface ReactionSummary {
  emoji: string;
  count: number;
  you: boolean;
}

export interface PollOption {
  id: string;
  text: string;
  votes: number;
  voted: boolean;
  // Set only on a scheduling poll — this option is a candidate date.
  starts_at: string | null;
  all_day: boolean;
}

export interface Poll {
  id: string;
  multiple_choice: boolean;
  closes_at: string | null;
  closed_at: string | null;
  is_closed: boolean;
  total_voters: number;
  // Whether YOU have answered. Derived server-side from your votes, never
  // stored — it's what folds a pinned poll away once you've replied, and
  // retracting a vote un-folds it with nothing left over to go stale.
  you_voted: boolean;
  // True when the options are candidate dates, so the winner can become an
  // event. Derived server-side from the options themselves.
  is_scheduling: boolean;
  // The calendar event this poll produced, once someone promoted it.
  event_id: string | null;
  options: PollOption[];
}

// Compact group attribution attached to a post shown in the main feed.
export interface PostGroup {
  id: string;
  name: string;
  visibility: "public" | "private";
}

export interface Post {
  id: string;
  author: Author | null;
  group_id: string | null;
  // The post's group (null for community posts) — for feed attribution.
  group: PostGroup | null;
  // Owner broadcast surfaced to the whole community's main feed.
  is_announcement: boolean;
  // Hashtag-style labels (normalized).
  tags: string[];
  body_html: string;
  body_json: TipTapDoc;
  reactions: ReactionSummary[];
  edited: boolean;
  removed: boolean;
  removed_at?: string | null;
  removed_by?: Author | null;
  created_at: string;
  last_activity_at: string;
  // The room slice this card is a lens onto. Every post has one — a post IS a
  // promoted message — so a null here means a broken row, not another kind.
  promotion: PromotionBlock | null;
  // ORIGIN label — which channel this landed from; null when authored straight
  // into the stream. Pairs with `tags` (PURPOSE) to make the stream skimmable.
  origin: PostOrigin | null;
}

export interface PostOrigin {
  room_id: string;
  label: string;
}

export interface PromotionBlock {
  room_id: string;
  // Origin label — which channel this landed from.
  room_label: string;
  // The messages it holds, oldest first; fixed when promoted.
  message_ids: string[];
  message_count: number;
  participants: number;
  // Reactions and replies made from the card target this message, so
  // engagement lands in the conversation rather than beside it.
  anchor_message_id: string | null;
  anchor: ChatMessage | null;
  preview: ChatMessage[];
  can_open: boolean;
  // Replies live on the post. The card carries the newest few, oldest first;
  // GET /api/posts/:id/replies pages through them all.
  reply_count: number;
  replies: ChatMessage[];
  // Answering is for members of the room it was promoted from.
  can_reply: boolean;
}

export interface FeedPage {
  items: Post[];
  next_cursor: string | null;
}

export interface ToggleResult {
  target_type: string;
  target_id: string;
  reacted: boolean;
  reactions: ReactionSummary[];
  // Only on a gold-star toggle: your hand after it (utils/goldStar.ts).
  gold_stars?: GoldStarHand;
}

// Minimal TipTap doc we generate from plain text (chat messages, titles). The
// rich composer produces the full schema; both POST the same body_json.
export interface TipTapDoc {
  type: "doc";
  content: unknown[];
}

export function textToDoc(text: string): TipTapDoc {
  const blocks = text.split(/\n{2,}/);
  const content = blocks.map((block) => {
    const lines = block.split("\n");
    const inline: unknown[] = [];
    lines.forEach((line, i) => {
      if (i > 0) inline.push({ type: "hardBreak" });
      if (line) inline.push({ type: "text", text: line });
    });
    return { type: "paragraph", content: inline };
  });
  return { type: "doc", content };
}

export const postsApi = {
  // groupId scopes the feed to a single group (omit = the main community feed).
  // `tag` filters by PURPOSE, `room` by ORIGIN (threads that landed from a
  // given channel) — the two label axes the stream is skimmed by.
  feed: (cursor?: string, groupId?: string, tag?: string, room?: string) => {
    const params = new URLSearchParams();
    if (groupId) params.set("group", groupId);
    if (tag) params.set("tag", tag);
    if (room) params.set("room", room);
    const qs = params.toString();
    return api.get<FeedPage>(withCursor(qs ? `/api/posts?${qs}` : "/api/posts", cursor));
  },
  get: (id: string) => api.get<Post>(`/api/posts/${id}`),
  /** A post's replies, oldest first, 50 a page. */
  replies: (id: string, cursor?: string | null) =>
    api.get<{ items: ChatMessage[]; next_cursor: string | null }>(
      `/api/posts/${id}/replies${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`,
    ),
  remove: (id: string) => api.delete(`/api/posts/${id}`),
  toggleReaction: (
    targetType: "post" | "message",
    targetId: string,
    emoji: string,
  ) =>
    api.post<ToggleResult>("/api/reactions", { target_type: targetType, target_id: targetId, emoji }),
  /** Your gold-star hand — left this week, and when the next comes back. */
  goldStars: () => api.get<GoldStarHand>("/api/reactions/gold-stars"),
  /** Who put [emoji] there, oldest first. Asked on hover — see useReactors for
   *  why the names are not on every reaction summary instead. */
  reactors: (targetType: "post" | "message", targetId: string, emoji: string) => {
    // Built by hand, as photosApi does: `api.get` takes a URL and nothing else,
    // and the emoji in particular has to be encoded rather than concatenated.
    const q = new URLSearchParams({ target_type: targetType, target_id: targetId, emoji });
    return api.get<{ emoji: string; users: Author[] }>(`/api/reactions/reactors?${q}`);
  },
};
