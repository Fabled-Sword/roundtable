import { api } from "./client";
import type { Author } from "./posts";

export type RsvpResponse = "going" | "maybe" | "declined";

export interface RsvpCounts {
  going: number;
  maybe: number;
  declined: number;
}

export interface EventSummary {
  id: string;
  title: string;
  description: string | null;
  location: string | null;
  starts_at: string;
  ends_at: string | null;
  all_day: boolean;
  recurrence: string | null;
  recurrence_summary: string | null;
  // Set when this row is one expanded occurrence of a recurring series.
  occurrence_start: string | null;
  group_id: string | null;
  created_at: string;
  rsvp_counts: RsvpCounts;
  my_response: RsvpResponse | null;
}

export interface EventDetail extends EventSummary {
  attendees: { going: Author[]; maybe: Author[]; declined: Author[] };
  can_manage: boolean;
  can_participate: boolean;
}

export interface CreateEventInput {
  title: string;
  starts_at: string;
  ends_at?: string;
  all_day?: boolean;
  location?: string;
  description?: string;
  group_id?: string;
  // Recurrence — see utils/recurrence.repeatPayload.
  repeat_freq?: string | null;
  repeat_interval?: number;
  repeat_until?: string;
  repeat_count?: number;
}

function query(groupId?: string, range?: { from?: string; to?: string }): string {
  const params = new URLSearchParams();
  if (groupId) params.set("group", groupId);
  if (range?.from) params.set("from", range.from);
  if (range?.to) params.set("to", range.to);
  const qs = params.toString();
  return qs ? `/api/events?${qs}` : "/api/events";
}

export const eventsApi = {
  list: (groupId?: string, range?: { from?: string; to?: string }) =>
    api.get<{ items: EventSummary[] }>(query(groupId, range)),
  get: (id: string) => api.get<EventDetail>(`/api/events/${id}`),
  create: (input: CreateEventInput) => api.post<EventSummary>("/api/events", input),
  update: (id: string, patch: Partial<CreateEventInput>) =>
    api.patch<EventSummary>(`/api/events/${id}`, patch),
  remove: (id: string) => api.delete(`/api/events/${id}`),
  rsvp: (id: string, response: RsvpResponse) =>
    api.put<{ response: RsvpResponse }>(`/api/events/${id}/rsvp`, { response }),
  clearRsvp: (id: string) => api.delete(`/api/events/${id}/rsvp`),
  skip: (id: string, occurrenceStart: string) =>
    api.post<{ status: string }>(`/api/events/${id}/skip`, { occurrence_start: occurrenceStart }),
};
