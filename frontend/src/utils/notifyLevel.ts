export type NotifyLevel = "all" | "mentions" | "none";

/**
 * How much a conversation may interrupt you, in the member's words.
 *
 * The three settings live here rather than in each surface that offers them —
 * the rail's context menu and the room's info panel both draw this list, and
 * two copies would be two vocabularies for one setting. Server side:
 * notifications/levels.py.
 */
export const NOTIFY_LEVELS: { value: NotifyLevel; label: string; hint: string }[] = [
  { value: "all", label: "Every message", hint: "Notify me about anything said here" },
  { value: "mentions", label: "Only when I'm named", hint: "The usual setting" },
  { value: "none", label: "Nothing", hint: "No notifications, and keep it out of catch-up" },
];

/**
 * Silenced — the old `muted`, and the only level that changes how a room LOOKS.
 *
 * `all` and `mentions` differ in what reaches you, not in what the rail shows:
 * a room you asked to hear everything from is not a room that should shout at
 * you from the sidebar as well.
 */
export function isSilenced(room: { notify_level?: NotifyLevel }): boolean {
  return room.notify_level === "none";
}
