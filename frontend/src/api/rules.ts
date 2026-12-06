import { api } from "./client";

export interface Rule {
  id: string;
  title: string;
  body: string;
  position: number;
  highlighted: boolean;
  created_at: string;
}

export const rulesApi = {
  // Member-facing: the ordered list + ack state for the on-change banner.
  list: () => api.get<{ items: Rule[]; version: number; needs_ack: boolean }>("/api/rules"),
  ack: () => api.post<{ version: number; needs_ack: boolean }>("/api/rules/ack"),
};
