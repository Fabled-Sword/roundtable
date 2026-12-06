import { api } from "./client";

export interface TagSuggestion {
  label: string;
  count: number;
}

export const tagsApi = {
  // Composer autocomplete — `q` is the typed prefix (empty = most-used overall).
  autocomplete: (q: string) =>
    api.get<{ items: TagSuggestion[] }>(`/api/tags?q=${encodeURIComponent(q)}`),
  // Most-used tags recently, for the discovery rail.
  trending: () => api.get<{ items: TagSuggestion[] }>("/api/tags/trending"),
};
