import { api } from "./client";

export interface DisplayBadge {
  id: string;
  key: string;
  name: string;
  description: string;
  icon: string;
  color: string;
  category: string;
  is_auto: boolean;
  track: string | null;
  tier: number | null;
  tier_count: number | null;
}

interface DisplayResponse {
  badges: Record<string, DisplayBadge>; // badge_id -> badge
  displays: Record<string, string[]>; // user_id -> badge_id[] (≤3, display order)
}

export const badgesApi = {
  // App-wide registry of the badges shown next to each member's name.
  display: () => api.get<DisplayResponse>("/api/badges/display"),
  // Set the caller's pinned badges (≤3, must be earned). Returns the stored set.
  setPins: (badgeIds: string[]) =>
    api.patch<{ pinned: string[] }>("/api/badges/pins", { badge_ids: badgeIds }),
};
