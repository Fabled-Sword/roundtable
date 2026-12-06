import { api } from "./client";

// One member's row in the home right-rail roster.
export interface RosterUser {
  id: string;
  display_name: string;
  handle: string;
  avatar_path: string | null;
  status_text: string | null;
  last_seen_at: string | null;
  online: boolean;
}

export const presenceApi = {
  roster: () => api.get<{ users: RosterUser[] }>("/api/presence/roster"),
};
