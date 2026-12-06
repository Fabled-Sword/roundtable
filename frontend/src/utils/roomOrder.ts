import type { ChatRoom } from "../api/chat";

/**
 * What order the rail's channels are in.
 *
 * Extracted from `useChat` because it is the one rule in that file with an
 * answer that can be wrong in a way nobody notices: a sort that quietly falls
 * back to insertion order still renders a list, and a list in the wrong order
 * looks exactly like a list in the right one.
 */

/**
 * A person's own arrangement, which wins over any rule the app would apply.
 *
 * Returns null when pins say nothing about this pair — both unpinned — so the
 * caller can fall through to whatever orders the rest of its list.
 */
export function byPin(a: Pick<ChatRoom, "pinned" | "pin_order">, b: Pick<ChatRoom, "pinned" | "pin_order">): number | null {
  if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
  if (a.pinned && b.pinned) return (a.pin_order ?? 0) - (b.pin_order ?? 0);
  return null;
}

/**
 * The channels, in an order that does not change.
 *
 * A place that moves is not a place. `position` is an order somebody chose and
 * everybody sees, so a member can point at a channel without reading the list
 * first — which is most of what makes a sidebar feel calm.
 *
 * Name breaks a tie, and that is not decoration: each space numbers its own
 * channels from 1, so two rooms in different spaces routinely share a position.
 * The rail draws them under separate headings, so the tiebreak only ever
 * decides between two rooms whose orders were never comparable.
 */
export function byPlace(a: ChatRoom, b: ChatRoom): number {
  const pinned = byPin(a, b);
  if (pinned !== null) return pinned;
  if (a.position !== b.position) return a.position - b.position;
  return (a.name ?? "").localeCompare(b.name ?? "", undefined, { sensitivity: "base" });
}
