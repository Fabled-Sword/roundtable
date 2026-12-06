import type { ChatMessage } from "../api/chat";

/**
 * The tombstone the server would have sent, applied to a message that arrived
 * live.
 *
 * A realtime message is ONE payload broadcast to the whole room, so the server
 * cannot filter it per recipient the way it filters everything it serves over
 * HTTP (chat/serialize.py). This is the same shape, built client-side, so a
 * blocked member's live arrival looks exactly like their history does after a
 * reload — rather than appearing in full until you refresh.
 *
 * The body and the author are dropped rather than merely hidden in the
 * template: they end up in the room-list preview, in reply excerpts, and in
 * anything else that reads a message, and a cover that only one component knows
 * about is a cover the next component forgets.
 */
export function maskBlocked(message: ChatMessage): ChatMessage {
  return {
    ...message,
    author: null,
    body_html: "",
    reactions: [],
    reply_to: null,
    poll: null,
    pinned: false,
    pin_pending: false,
    removed: false,
    removed_by: null,
    blocked: true,
  };
}
