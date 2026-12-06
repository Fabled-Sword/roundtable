import { api, ApiError } from "./client";
import type { Author } from "./posts";

// How someone gets in — independent of `visibility`, which is only about
// whether they can find it. A group can be listed and still want to be asked.
export type JoinPolicy = "open" | "request" | "invite";

// Review lifecycle. A `pending` group reaches nobody but its creator; a
// `rejected` one carries the reason back to them.
export type GroupStatus = "pending" | "active" | "rejected";

export interface Group {
  id: string;
  name: string;
  description: string | null;
  // The space's own picture, as a media relpath (same shape as a user's
  // avatar_path). null = none chosen; surfaces draw a monogram instead.
  avatar_path: string | null;
  visibility: "public" | "private";
  join_policy: JoinPolicy;
  status: GroupStatus;
  rejection_reason: string | null;
  created_at: string;
  // Viewer-relative.
  role: "owner" | "member" | null;
  is_member: boolean;
  // Has the viewer muted this group's posts from their own main feed?
  feed_muted: boolean;
  member_count: number | null;
}

export interface GroupMemberUser extends Author {
  group_role: "owner" | "member";
}

// A chat channel inside a space. Thinner than ChatRoom on purpose — this is a
// directory entry on the space's page, not the room itself.
export interface GroupChannel {
  id: string;
  name: string | null;
  // Where it sits in the space's list — the same `rooms.position` the sidebar
  // sorts by, so arranging a space here rearranges it everywhere.
  position: number;
  created_at: string;
}

export interface GroupDetail extends Group {
  members: GroupMemberUser[];
  // Empty for a non-member browsing a public space: they can see it exists,
  // not what's inside it.
  channels: GroupChannel[];
}

export interface CreateGroupInput {
  name: string;
  description?: string;
  visibility: "public" | "private";
  join_policy?: JoinPolicy;
}

export type UpdateGroupInput = Partial<CreateGroupInput>;

// An offer that hasn't been answered. Neither side is a membership yet — that
// is the point (see models/group_offer.py).
export interface GroupInvitation {
  id: string;
  group: Group;
  message: string | null;
  created_at: string;
  invited_by: Author | null;
}

export interface GroupJoinRequest {
  id: string;
  user: Author;
  message: string | null;
  created_at: string;
}

// A group the directory already holds that may cover a proposed one.
// `similarity` is 0–1; see groups/similar.py for what it measures.
export interface SimilarGroup extends Group {
  similarity: number;
}

// A proposal awaiting review, shown beside what it resembles — the reviewer's
// question is "does this already exist", so the comparison comes with it.
export interface PendingGroup extends Group {
  created_by: Author | null;
  similar: { id: string; name: string; description: string | null; similarity: number }[];
}

export const groupsApi = {
  list: () => api.get<{ items: Group[] }>("/api/groups"),
  get: (id: string) => api.get<GroupDetail>(`/api/groups/${id}`),
  create: (input: CreateGroupInput) => api.post<Group>("/api/groups", input),
  // Multipart, so it can't go through the JSON `api` helper — see uploadGroupAvatar.
  uploadAvatar: (id: string, file: File) => uploadGroupAvatar(id, file),
  update: (id: string, patch: UpdateGroupInput) => api.patch<Group>(`/api/groups/${id}`, patch),
  remove: (id: string) => api.delete(`/api/groups/${id}`),
  join: (id: string) => api.post<Group>(`/api/groups/${id}/join`),
  leave: (id: string) => api.delete(`/api/groups/${id}/membership`),
  // Toggle whether this group's posts appear in the viewer's own main feed.
  setFeedMuted: (id: string, feedMuted: boolean) =>
    api.patch<Group>(`/api/groups/${id}/membership`, { feed_muted: feedMuted }),
  removeMember: (id: string, userId: string) =>
    api.delete(`/api/groups/${id}/members/${userId}`),
  // Hand the space to somebody already in it. The owner's own succession, and
  // the only way an instance admin can unstick a space whose owner is gone —
  // there is no admin override for a space's other settings, by design.
  transferOwnership: (id: string, userId: string) =>
    api.post<{ status: string; owner_id: string }>(`/api/groups/${id}/owner`, {
      user_id: userId,
    }),

  // Owner invites someone. Creates an offer, not a membership — they decide.
  invite: (id: string, userId: string, message?: string) =>
    api.post<{ status: string }>(`/api/groups/${id}/invitations`, { user_id: userId, message }),
  // What the viewer is being asked to join.
  invitations: () => api.get<{ items: GroupInvitation[] }>("/api/groups/invitations"),
  answerInvitation: (invitationId: string, accept: boolean) =>
    api.post<Group | { status: string }>(`/api/groups/invitations/${invitationId}`, { accept }),

  // The mirror: asking to be let into a `request`-policy group.
  requestJoin: (id: string, message?: string) =>
    api.post<{ status: string }>(`/api/groups/${id}/requests`, { message }),
  requests: (id: string) =>
    api.get<{ items: GroupJoinRequest[] }>(`/api/groups/${id}/requests`),
  answerRequest: (requestId: string, accept: boolean) =>
    api.post<{ status: string }>(`/api/groups/requests/${requestId}`, { accept }),

  // Groups that may already cover what you're about to propose. Called from
  // the create form as you type — catching it here is cheaper for everyone
  // than catching it in review.
  similar: (name: string, description?: string) =>
    api.get<{ items: SimilarGroup[] }>(
      `/api/groups/similar?name=${encodeURIComponent(name)}` +
        (description ? `&description=${encodeURIComponent(description)}` : ""),
    ),
  // Review queue — needs the approve_groups capability.
  pending: () => api.get<{ items: PendingGroup[] }>("/api/groups/pending"),
  review: (id: string, approve: boolean, reason?: string) =>
    api.post<Group>(`/api/groups/${id}/review`, { approve, reason }),

  // Channels within a space. Owner-only; every current member is joined to a
  // new one automatically, since membership is of the space, not the channel.
  createChannel: (groupId: string, name: string) =>
    api.post<GroupChannel>(`/api/groups/${groupId}/channels`, { name }),
  renameChannel: (roomId: string, name: string) =>
    api.patch<GroupChannel>(`/api/groups/channels/${roomId}`, { name }),
  deleteChannel: (roomId: string) => api.delete(`/api/groups/channels/${roomId}`),
  // The whole list, not one channel and an index — two owners dragging at once
  // with per-channel writes settle on an order neither of them chose.
  reorderChannels: (groupId: string, roomIds: string[]) =>
    api.patch<{ items: GroupChannel[] }>(`/api/groups/${groupId}/channels/order`, {
      room_ids: roomIds,
    }),
};

/**
 * Give a space its picture.
 *
 * Multipart, so it goes through `fetch` rather than the JSON `api` helper —
 * exactly as `uploadAvatar` does for a person, and returning the updated record
 * the same way so the caller never has to refetch to see the result.
 */
export async function uploadGroupAvatar(id: string, file: File): Promise<Group> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`/api/groups/${id}/avatar`, {
    method: "POST",
    credentials: "same-origin",
    body: form,
  });
  const text = await res.text();
  const parsed = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, parsed);
  return parsed as Group;
}
