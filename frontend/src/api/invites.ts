import { api } from "./client";

export type InviteStatus = "active" | "used" | "expired" | "revoked";

export interface Invite {
  id: string;
  token: string;
  url: string;
  email: string | null;
  note: string | null;
  max_uses: number;
  uses: number;
  expires_at: string | null;
  revoked_at: string | null;
  created_at: string;
  status: InviteStatus;
  created_by_name?: string;
}

export interface CreateInvite {
  email?: string;
  note?: string;
  max_uses?: number;
  expires_in_days?: number;
}

export interface InviteValidation {
  valid: boolean;
  email?: string | null;
  note?: string | null;
}

export const invitesApi = {
  list: () => api.get<{ items: Invite[] }>("/api/invites"),
  create: (body: CreateInvite) => api.post<Invite>("/api/invites", body),
  revoke: (id: string) => api.delete<Invite>(`/api/invites/${id}`),
  validate: (token: string) =>
    api.get<InviteValidation>(`/api/invites/validate?token=${encodeURIComponent(token)}`),
};
