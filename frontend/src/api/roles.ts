import { api } from "./client";
import type { Author } from "./posts";

export interface RoleBadgeData {
  id: string;
  name: string;
  color: string;
  position: number;
}

export interface Role extends RoleBadgeData {
  // Whether `@name` reaches this role's members. The switch that keeps role
  // mentions from becoming the `@everyone` this instance deliberately doesn't
  // have — a role every member holds would otherwise be exactly that.
  mentionable: boolean;
  capabilities: string[];
  member_count: number;
  members: Author[];
}

interface RolesListResponse {
  items: Role[];
  capabilities: string[];
}

interface BadgesResponse {
  roles: RoleBadgeData[];
  assignments: Record<string, string[]>; // user_id -> role_id[]
}

export interface RolePatch {
  name?: string;
  color?: string;
  position?: number;
  mentionable?: boolean;
  capabilities?: string[];
}

export const roleApi = {
  list: () => api.get<RolesListResponse>("/api/roles"),
  create: (name: string, color: string) => api.post<Role>("/api/roles", { name, color }),
  update: (id: string, patch: RolePatch) => api.patch<Role>(`/api/roles/${id}`, patch),
  remove: (id: string) => api.delete(`/api/roles/${id}`),
  addMember: (id: string, userId: string) =>
    api.post<Role>(`/api/roles/${id}/members`, { user_id: userId }),
  removeMember: (id: string, userId: string) =>
    api.delete<Role>(`/api/roles/${id}/members/${userId}`),
  badges: () => api.get<BadgesResponse>("/api/roles/badges"),
};
