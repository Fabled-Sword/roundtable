import type { NotifyLevel } from "../utils/notifyLevel";
import { api, withCursor } from "./client";
import type { PinWindow } from "./pins";
import type { Author, Poll, ReactionSummary, TipTapDoc } from "./posts";

/** One candidate date in a scheduling poll. The date is the label, so `text`
 *  is an optional note ("after the game"). */
export interface PollDateOption {
  text: string;
  starts_at: string;
  all_day: boolean;
}

/** A poll being asked, as the composer builds it. Plain strings ask "which
 *  one"; dated options ask "which day", and the winner of a closed scheduling
 *  poll can become a calendar event. Every option is dated or none is.
 *  `closes_at` is required: a channel poll pins itself, and a pin with no
 *  clock never lets go. */
export interface PollDraft {
  options: string[] | PollDateOption[];
  closes_at: string;
  multiple_choice: boolean;
}

export interface ReplyStub {
  id: string;
  author: Author | null;
  excerpt: string;
  deleted: boolean;
}

export interface PromotedIn {
  post_id: string;
  reply_count: number;
}

export interface ChatMessage {
  id: string;
  room_id: string;
  // Set on a reply to a promoted post: it belongs to that post, not to the
  // channel's timeline.
  thread_post_id?: string | null;
  author: Author | null;
  body_html: string | null;
  removed: boolean;
  removed_at?: string | null;
  removed_by?: Author | null;
  reactions: ReactionSummary[];
  edited: boolean;
  created_at: string;
  reply_to: ReplyStub | null;
  pinned: boolean;
  pin_pending: boolean;
  pin_starts_at: string | null;
  pin_expires_at: string | null;
  // A poll asked in this message, or null. `you_voted` is what folds a pinned
  // poll away for someone who has already answered.
  poll: Poll | null;
  // How many live replies quote this message. The replies stay in the timeline
  // where they were said — this only says there's a thread worth gathering.
  reply_count: number;
  // The posts this message was promoted into, oldest first. The channel marks
  // it and links to the post, which is where its replies are.
  promoted_in?: PromotedIn[];
  // The viewer blocked this author, so the server sent a tombstone: no body, no
  // name, no reactions. A tombstone rather than a gap keeps the replies around
  // it readable. Per viewer — the author sees their own message intact.
  blocked: boolean;
}

export interface ChatRoom {
  id: string;
  kind: "dm" | "standing";
  name: string | null;
  auto_join: boolean;
  // The space this channel belongs to; null = main space (community rooms, DMs).
  // `group_name` rides along because several spaces will each have a `general`.
  group_id: string | null;
  group_name: string | null;
  // The space's picture, so the rail's heading can wear the space's identity.
  group_avatar_path: string | null;
  // Where this channel sits in its space's list, for everybody — an admin's
  // arrangement, not a personal one. 0 on a DM, which has no fixed home.
  position: number;
  members: Author[];
  last_message: ChatMessage | null;
  unread_count: number;
  // Of those, how many named you. The rail shows a count only for these.
  mention_count: number;
  // Where this member stopped reading — the anchor for the "New messages"
  // line. Null for a room they have never opened.
  last_read_at: string | null;
  updated_at: string;
  pinned: boolean;
  pin_order: number | null;
  notify_level: NotifyLevel;
  role: "member" | "admin";
}

export interface MessagePage {
  items: ChatMessage[];
  next_cursor: string | null;
  // Anchored fetches only (`until`): whether the named message is in this page.
  // False means it is further back than one jump reads — see UNTIL_MAX.
  reached: boolean;
}

export interface RoomLink {
  href: string;
  text: string;
  message_id: string;
  created_at: string;
  author: Author | null;
}

export const chatApi = {
  rooms: () => api.get<{ items: ChatRoom[] }>("/api/chat/rooms"),
  links: (roomId: string) => api.get<{ items: RoomLink[] }>(`/api/chat/rooms/${roomId}/links`),
  createDm: (userId: string) => api.post<ChatRoom>("/api/chat/rooms", { kind: "dm", user_id: userId }),
  createStanding: (name: string, memberIds: string[]) =>
    api.post<ChatRoom>("/api/chat/rooms", { kind: "standing", name, member_ids: memberIds }),
  // `until` asks the server to read back far enough to include that message,
  // rather than taking the next page — one request for a jump instead of five.
  messages: (roomId: string, cursor?: string, until?: string) => {
    const base = withCursor(`/api/chat/rooms/${roomId}/messages`, cursor);
    const url = until ? `${base}${base.includes("?") ? "&" : "?"}until=${encodeURIComponent(until)}` : base;
    return api.get<MessagePage>(url);
  },
  send: (roomId: string, bodyJson: TipTapDoc, replyToId?: string | null, poll?: PollDraft) =>
    api.post<ChatMessage>(`/api/chat/rooms/${roomId}/messages`, {
      body_json: bodyJson,
      reply_to_id: replyToId ?? null,
      ...(poll ? { poll } : {}),
    }),
  /** Reply on a post promoted from `roomId`. It is a message of that room, but
   *  it lives on the post and never shows in the channel. `replyToId` may be
   *  another reply on the post or one of the messages it promoted. */
  replyOnPost: (roomId: string, postId: string, bodyJson: TipTapDoc, replyToId?: string | null) =>
    api.post<ChatMessage>(`/api/chat/rooms/${roomId}/messages`, {
      body_json: bodyJson,
      reply_to_id: replyToId ?? null,
      thread_post_id: postId,
    }),
  edit: (messageId: string, bodyJson: TipTapDoc) =>
    api.put<ChatMessage>(`/api/chat/messages/${messageId}`, { body_json: bodyJson }),
  remove: (messageId: string) => api.delete(`/api/chat/messages/${messageId}`),
  markRead: (roomId: string) => api.post(`/api/chat/rooms/${roomId}/read`),
  /** Clear every unread at once. `rooms` counts the conversations that actually
   *  went quiet, not the ones you belong to. */
  markAllRead: () => api.post<{ rooms: number }>("/api/chat/rooms/read"),
  receipts: (roomId: string) =>
    api.get<{ receipts: Record<string, string> }>(`/api/chat/rooms/${roomId}/receipts`),
  pinMessage: (messageId: string, pinned: boolean, window?: PinWindow) =>
    api.post<ChatMessage>(`/api/chat/messages/${messageId}/pin`, { pinned, ...(window ?? {}) }),
  pinnedMessages: (roomId: string) =>
    api.get<{ items: ChatMessage[] }>(`/api/chat/rooms/${roomId}/pinned`),
  /** Every live reply quoting a message, oldest first. A lens over the
   *  timeline — these rows are still in the room where they were said. */
  replies: (messageId: string) =>
    api.get<{ items: ChatMessage[] }>(`/api/chat/messages/${messageId}/replies`),
  pin: (roomId: string, pinned: boolean) =>
    api.post(`/api/chat/rooms/${roomId}/pin`, { pinned }),
  reorderPins: (orderedIds: string[]) =>
    api.post("/api/chat/rooms/pins/reorder", { ordered_ids: orderedIds }),
  notifyLevel: (roomId: string, level: NotifyLevel) =>
    api.post(`/api/chat/rooms/${roomId}/notify-level`, { level }),
  leave: (roomId: string) => api.delete(`/api/chat/rooms/${roomId}/membership`),
};

// Realtime event shapes pushed over /api/chat/ws.
export type ChatEvent =
  | { type: "message"; room_id: string; message: ChatMessage }
  // A reply on a post promoted from this room. Its own type so a channel view
  // never takes it for one of its messages.
  // reply_count is the post's count after this reply (and after an edit, the
  // same count).
  | { type: "post_reply"; room_id: string; post_id: string; message: ChatMessage; reply_count?: number }
  | { type: "post_reply_deleted"; room_id: string; post_id: string; message_id: string; reply_count: number }
  // Messages of this room just became a post, or a removed post was put back
  // (which carries the replies it already has).
  | { type: "messages_promoted"; room_id: string; post_id: string; message_ids: string[]; reply_count?: number }
  // A post made from messages of this room was taken down.
  | { type: "messages_unpromoted"; room_id: string; post_id: string; message_ids: string[] }
  | { type: "message_edited"; room_id: string; message: ChatMessage }
  | { type: "message_deleted"; room_id: string; message_id: string }
  | { type: "message_pinned"; room_id: string; message: ChatMessage }
  | { type: "message_unpinned"; room_id: string; message_id: string }
  | { type: "typing"; room_id: string; user_id: string }
  | { type: "read"; room_id: string; user_id: string; last_read_at: string }
  // Something in the room changed but was too large to ride the socket
  // (pg_notify caps payloads at 8KB; bodies can be 50KB). A nudge, not the
  // content: refetch the room instead of patching from the frame.
  | { type: "room_refresh"; room_id: string };
