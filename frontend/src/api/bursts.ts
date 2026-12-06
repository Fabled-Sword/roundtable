import { api } from "./client";
// Type-only: a burst card renders real chat messages, same as a promotion card.
import type { ChatMessage } from "./chat";

// A lively stretch of conversation the engine found and nobody has named yet.
// The same shape as a promotion's block, minus everything a human supplies —
// because that is exactly what it is: a promotion waiting for a title.
export interface Burst {
  id: string;
  room_id: string;
  // Origin label — which channel it's happening in.
  room_label: string;
  started_at: string;
  ends_at: string | null;
  // Still going, so it's still growing.
  live: boolean;
  message_count: number;
  participants: number;
  anchor_message_id: string | null;
  anchor: ChatMessage | null;
  preview: ChatMessage[];
  // Plain-language reason this is on screen ("6 people, 40 messages — you
  // weren't there"). Rendered verbatim; never a score.
  why: string;
  can_open: boolean;
}

export const burstsApi = {
  // Conversations worth catching up on, ranked for the signed-in viewer.
  // Deliberately unpaginated — a short honest list is the whole point.
  missed: (limit?: number) =>
    api.get<{ items: Burst[] }>(`/api/bursts/missed${limit ? `?limit=${limit}` : ""}`),
  // The one conversation in a room worth offering to promote, or null.
  nomination: (roomId: string) =>
    api.get<{ item: Burst | null }>(`/api/bursts/nomination?room=${encodeURIComponent(roomId)}`),
};
