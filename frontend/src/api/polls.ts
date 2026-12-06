import { api } from "./client";
import type { EventSummary } from "./events";
import type { Poll } from "./posts";

// What the organiser supplies when turning a decided date into a real event.
// `option_id` is optional — omitted, the server takes the winner.
export interface PromoteInput {
  title: string;
  option_id?: string;
  duration_minutes?: number;
  location?: string;
  description?: string;
}

export const pollsApi = {
  // Replace the caller's selections for the poll with `optionIds` (single-choice
  // sends one; multiple-choice sends the full set).
  vote: (pollId: string, optionIds: string[]) =>
    api.post<Poll>(`/api/polls/${pollId}/vote`, { option_ids: optionIds }),
  close: (pollId: string) => api.post<Poll>(`/api/polls/${pollId}/close`),
  // Scheduling polls only, and only once the poll is closed: the winning date
  // becomes a calendar event in the poll's own audience.
  promote: (pollId: string, input: PromoteInput) =>
    api.post<{ poll: Poll; event: EventSummary }>(`/api/polls/${pollId}/promote`, input),
};
