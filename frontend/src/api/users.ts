import { api } from "./client";
import type { Author, Post } from "./posts";

export interface HandleChangeRequest {
  id: string;
  user_id: string;
  requested_handle: string;
  status: "pending" | "approved" | "rejected" | "cancelled";
  note: string | null;
  decision_note: string | null;
  decided_at: string | null;
  created_at: string;
  requester?: Author | null;
}

/** One channel a viewer and a member are both in.
 *
 * `group` is the space it belongs to, or null for the main space. Nested rather
 * than the rail's flat group_id/group_name pair because a row drawing this asks
 * one question — which space, if any — and two parallel nullable fields are two
 * chances to disagree.
 */
export interface SharedRoom {
  id: string;
  kind: string;
  name: string | null;
  group: { id: string; name: string | null } | null;
}

export const usersApi = {
  // Read-only member directory (public fields) for member pickers — available to
  // any signed-in member, so delegated managers don't need the admin user list.
  directory: () => api.get<{ items: Author[] }>("/api/users/directory"),

  // Where you and this member already overlap. The intersection is computed
  // server-side from BOTH membership sets, so the list can never contain a room
  // the viewer isn't in — see users/routes.py, which is where that guarantee
  // lives and where it has to stay.
  sharedRooms: (userId: string) =>
    api.get<{ items: SharedRoom[]; total: number }>(`/api/users/${userId}/shared-rooms`),

  // What the community kept of what this member said — promotions whose
  // stretch of conversation contains something they wrote. Filtered by the
  // same `readable_by` the stream uses, so a promotion of a private space's
  // channel never surfaces to somebody outside it.
  lifted: (userId: string) =>
    api.get<{ items: Post[] }>(`/api/users/${userId}/lifted`),

  // Handle change is request → admin approval (the handle is a unique public ID).
  handleRequest: () =>
    api.get<{ request: HandleChangeRequest | null }>("/api/users/me/handle-request"),
  requestHandle: (handle: string, note?: string) =>
    api.post<HandleChangeRequest>("/api/users/me/handle-request", { handle, note }),
  cancelHandleRequest: () => api.delete("/api/users/me/handle-request"),
};
