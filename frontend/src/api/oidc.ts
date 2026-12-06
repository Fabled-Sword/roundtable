import { api } from "./client";

// One external identity linked to the current user's account.
export interface LinkedIdentity {
  provider: string; // slug
  label: string;
  available: boolean; // false if the provider was removed from the registry
  linked_at: string;
}

export const oidcApi = {
  links: () => api.get<{ items: LinkedIdentity[]; has_password: boolean }>("/api/auth/oidc/links"),
  unlink: (slug: string) => api.delete(`/api/auth/oidc/links/${slug}`),
  // Connecting is a full-page navigation (OIDC redirect), not an XHR: ?link=1
  // tells the callback to attach to the logged-in user instead of logging in.
  linkStartUrl: (slug: string) => `/api/auth/oidc/${slug}/start?link=1`,
};
