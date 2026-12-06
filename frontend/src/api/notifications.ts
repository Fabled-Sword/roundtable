import { api } from "./client";
import type { Author } from "./posts";

/** The nouns a notification needs to say anything, resolved by the server at
 *  read time. Present only on the kinds that need it. */
export interface NotificationContext {
  // role_granted / role_revoked. `role` is null if the title has since been
  // deleted — the kind still says what happened.
  role?: { name: string; color: string } | null;
  // The channels that title is an audience for, RIGHT NOW rather than when the
  // notification was written, so what it says is what the reader can act on.
  rooms?: { id: string; name: string | null }[];
  // room_added.
  room?: { id: string; name: string | null } | null;
  // pledge_granted / pledge_lapsed for a space. Absent if it has since been deleted.
  space?: { id: string; name: string };
  // achievement: the badge that was earned. Absent if it has since been deleted.
  badge?: { name: string; icon: string; description: string };
  // level_up: the level the member holds NOW. There is no record of the number
  // a particular notification was for, so it is worded as "now".
  level?: number;
}

export interface Notification {
  id: string;
  kind: string;
  actor: Author | null;
  source_type: string;
  source_id: string;
  link: string | null;
  context?: NotificationContext;
  read: boolean;
  created_at: string;
}

export interface NotificationPage {
  items: Notification[];
  next_cursor: string | null;
}

export const notificationsApi = {
  list: (cursor?: string) =>
    api.get<NotificationPage>(
      `/api/notifications${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`,
    ),
  unreadCount: () => api.get<{ count: number }>("/api/notifications/unread_count"),
  markRead: (ids?: string[]) => api.post("/api/notifications/read", ids ? { ids } : {}),
};
