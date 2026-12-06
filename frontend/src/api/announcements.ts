import { api } from "./client";

export type Importance = "info" | "warning" | "critical";

export interface Announcement {
  id: string;
  heading: string;
  body: string;
  importance: Importance;
  // The window it is live for. Both are required — an announcement with no end
  // is a banner somebody forgets to take down.
  starts_at: string;
  ends_at: string;
  created_at: string;
  updated_at: string;
}

export interface AnnouncementDraft {
  heading: string;
  body: string;
  importance: Importance;
  starts_at: string;
  ends_at: string;
}

export const announcementsApi = {
  // What is live for ME, right now — the server decides both halves (the clock,
  // and what this viewer has put away), so the ribbon renders what it is given.
  live: () => api.get<{ items: Announcement[] }>("/api/announcements"),
  dismiss: (id: string) => api.post(`/api/announcements/${id}/dismiss`),
};
