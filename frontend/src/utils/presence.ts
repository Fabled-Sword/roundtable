import type { RosterUser } from "../api/presence";

/**
 * How the roster describes somebody who isn't here.
 *
 * Lifted out of MemberRail when the rail stopped standing down inside a room:
 * the same row is now drawn in two sections, and a label that
 * lives inside one component is a label the other section quietly does without.
 */

/** For sorting: most recently seen first, never-seen last. */
export function lastSeenMs(u: RosterUser): number {
  return u.last_seen_at ? Date.parse(u.last_seen_at) : 0;
}

/**
 * "Away 8m" / "Last seen 3 Aug, 9:14 PM".
 *
 * `now` is passed in rather than read here, so the caller can tick it and have
 * every label re-render — the same lesson the phone's frozen timestamps taught:
 * a clock read inside a render is a clock that stops.
 */
export function lastSeenLabel(u: RosterUser, now: number): string {
  if (!u.last_seen_at) return "Never seen";
  const min = Math.floor((now - Date.parse(u.last_seen_at)) / 60000);
  if (min < 1) return "Just now";
  if (min < 60) return `Away ${min}m`;
  const hr = Math.floor(min / 60);
  if (hr < 12) return `Away ${hr}h`;
  return `Last seen ${new Date(u.last_seen_at).toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  })}`;
}
