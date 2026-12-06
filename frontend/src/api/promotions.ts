import { api } from "./client";
import type { ChatMessage } from "./chat";
import type { Post } from "./posts";

/** The conversation proposed around a message, so the promote dialog opens
 *  with the exchange already chosen. */
export interface PromotionSuggestion {
  // Oldest first.
  message_ids: string[];
  anchor_message_id: string | null;
  anchor: ChatMessage | null;
  message_count: number;
  participants: number;
  // What the promoter picks from, oldest first: the suggested messages and a
  // few of the channel's on either side. `message_ids` start out chosen.
  messages: ChatMessage[];
}

export const promotionsApi = {
  /** Propose the conversation surrounding a message. */
  suggest: (roomId: string, messageId: string) =>
    api.get<PromotionSuggestion>(
      `/api/promotions/suggest?room=${encodeURIComponent(roomId)}&message=${encodeURIComponent(messageId)}`,
    ),

  /** Promote chosen messages of a room. The set is fixed from then on: what
   *  is said in the room afterwards is not part of the post.
   *
   *  `is_announcement` reaches past the source group into the whole community's
   *  stream — moderators only, and only from a channel that belongs to a group
   *  (a main-space channel's promotion is community-wide already). */
  create: (body: {
    room_id: string;
    message_ids: string[];
    title: string;
    tags?: string[];
    is_announcement?: boolean;
  }) => api.post<Post>("/api/promotions", body),

  /** Fix your own promotion's title — the only part of it the promoter wrote.
   *  `tags` omitted leaves labels alone; `[]` clears them. */
  retitle: (postId: string, title: string, tags?: string[]) =>
    api.patch<Post>(`/api/promotions/${postId}`, tags === undefined ? { title } : { title, tags }),
};
