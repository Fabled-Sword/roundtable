import { api } from "./client";
import type { Author, Post } from "./posts";

// A post someone with responsibility for its corner of the community vouched
// for. The other way into the review surface is a burst, which the engagement
// job finds on its own — see api/bursts.ts.
export interface Highlight {
  id: string;
  post: Post;
  // Why it's in front of you, in the highlighter's words. Optional.
  reason: string | null;
  created_at: string;
  // Highlights lapse on their own rather than waiting to be revoked.
  expires_at: string;
  // Null when the account is gone; the card falls back to "a moderator".
  highlighted_by: Author | null;
  // Whether THIS viewer can take it down (moderators anywhere; group owners
  // on their own group's posts). The server re-checks regardless.
  can_remove: boolean;
}

export const highlightsApi = {
  list: () => api.get<{ items: Highlight[] }>("/api/highlights"),
  create: (postId: string, reason?: string) =>
    api.post<Highlight>(`/api/posts/${postId}/highlight`, { reason }),
  remove: (postId: string) => api.delete<{ ok: boolean }>(`/api/posts/${postId}/highlight`),
};
