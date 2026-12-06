import { api } from "./client";
import type { Author, Post } from "./posts";
import type { Group } from "./groups";
import type { EventSummary } from "./events";
import type { ChatMessage } from "./chat";

// A chat-message result carries its room so the UI can show context ("in
// General") and link straight to it.
export interface SearchRoomRef {
  id: string;
  name: string | null;
  kind: "dm" | "standing" | null;
}

export type SearchMessage = ChatMessage & { room: SearchRoomRef };

// Where a message result opens: a reply on a post opens that post at the
// reply, since the channel never shows it; any other message opens its room.
export function messageResultLink(m: SearchMessage): string {
  return m.thread_post_id ? `/posts/${m.thread_post_id}?m=${m.id}` : `/rooms/${m.room.id}`;
}

export type SearchType = "posts" | "people" | "groups" | "events" | "messages";

// The grouped multi-type payload — one bucket per kind, plus `has_more` telling
// the UI which buckets have deeper results worth a "See all →".
export interface SearchResults {
  posts: Post[];
  people: Author[];
  groups: Group[];
  events: EventSummary[];
  messages: SearchMessage[];
  has_more: Record<SearchType, boolean>;
}

// One page of a single-kind "see all" list.
export interface SearchPage<T> {
  items: T[];
  next_offset: number | null;
  total: number;
}

const ALL_TYPES: SearchType[] = ["posts", "people", "groups", "events", "messages"];
const SECTION_PAGE = 30;

export const searchApi = {
  // Grouped multi-type search: the inline typeahead (small `limit`) and the
  // overview sections (a few each) share this one round trip.
  all: (q: string, limit: number, types: SearchType[] = ALL_TYPES) => {
    const params = new URLSearchParams({ q, limit: String(limit), types: types.join(",") });
    return api.get<SearchResults>(`/api/search?${params.toString()}`);
  },
  // A single kind, offset-paginated — the "See all" focused view.
  page: <T>(q: string, type: SearchType, offset: number, limit = SECTION_PAGE) => {
    const params = new URLSearchParams({ q, type, offset: String(offset), limit: String(limit) });
    return api.get<SearchPage<T>>(`/api/search?${params.toString()}`);
  },
};
