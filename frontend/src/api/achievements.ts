import { api } from "./client";

export interface EarnedBadge {
  id: string;
  key: string;
  name: string;
  description: string;
  icon: string;
  color: string;
  category: string;
  is_auto: boolean;
  // A rung of a track (one thing measured over time, with a ladder of tiers);
  // null on a one-off badge. A track appears once, at the highest tier held.
  track: string | null;
  tier: number | null;
  tier_count: number | null;
  awarded_at: string;
}

/** Your own place on one track — only ever in your own achievements. */
export interface TrackProgress {
  track: string;
  name: string;
  icon: string;
  color: string;
  unit: string;
  tier: number; // 0 = not started
  tier_count: number;
  tier_name: string | null;
  value: number;
  next: { tier: number; name: string; threshold: number } | null; // null = top tier held
  pct: number;
}

export interface LevelProgress {
  level: number;
  pct: number;
  at_max: boolean;
}

export interface Achievements {
  level: number;
  current_streak: number;
  longest_streak: number;
  progress: LevelProgress;
  badges: EarnedBadge[];
  pinned_badge_ids: string[];
  tracks?: TrackProgress[]; // present only when viewing your own
}

export const achievementsApi = {
  // A member's level, streaks, and earned badges. No raw scores — personal
  // progression, not a leaderboard.
  get: (userId: string) => api.get<Achievements>(`/api/users/${userId}/achievements`),
};
