import { api } from "./client";

/** One card in a section: a claim and its explanation, both plain text. */
export interface DisclosureItem {
  title: string;
  body: string;
}

/** What a section IS, which is the server's business; how it looks is the
 *  client's. `caveat` marks the half of the page that takes something back,
 *  and no client should render it as quietly as the rest. */
export type DisclosureTone = "neutral" | "thesis" | "caveat";

export interface DisclosureSection {
  key: string;
  heading: string;
  tone: DisclosureTone;
  /** Either of these may be empty — every section carries both so a client
   *  writes one renderer and a section added later needs no client change. */
  paragraphs: string[];
  items: DisclosureItem[];
}

export interface Disclosure {
  title: string;
  lede: string;
  /** Shown on the permanent page, where there is nothing to dismiss. */
  footer: string;
  sections: DisclosureSection[];
}

/** What a new member is told about how this place handles their things.
 *
 * `intro` is the operator's own paragraph and may be null. `disclosure` is the
 * page itself, written server-side in `src/roundtable/content/welcome.py`
 * because there are two clients: a second hand-written copy would be a second
 * set of claims about what the code does, free to drift from the first.
 */
export interface Welcome {
  version: number;
  needs_ack: boolean;
  intro: string | null;
  disclosure: Disclosure;
}

export const welcomeApi = {
  read: () => api.get<Welcome>("/api/welcome"),
  ack: () => api.post<{ version: number; needs_ack: boolean }>("/api/welcome/ack"),
};
