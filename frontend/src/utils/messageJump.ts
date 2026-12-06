// Scrolling the conversation to a specific message.
//
// This lives outside ChatConversation because the pinned list that asks for the
// jump is in the room's info panel, a different corner of the component tree.
// The operation is stateless — it finds the element by id and scrolls it — so a
// shared function is a truer home for it than a component ref reaching across
// the app.

// Message DOM ids are namespaced by room so jump-to works across several panels.
export function messageDomId(roomId: string, messageId: string, prefix = "msg"): string {
  return `${prefix}-${roomId}-${messageId}`;
}

/**
 * How many messages sit after [anchorId] — what "5 new messages" counts.
 *
 * From an anchor rather than from a remembered length, because a transcript
 * grows at BOTH ends: "Load earlier" prepends a page of history, and a
 * length-delta count would report thirty new messages for reading backwards.
 *
 * An anchor that is no longer in the list counts nothing rather than
 * everything. It is either a message loaded out of the window or one that never
 * existed, and both are better answered with silence than with a number the
 * reader would take at face value.
 */
export function countAfter(messages: readonly { id: string }[], anchorId: string | null): number {
  if (!anchorId) return 0;
  const i = messages.findIndex((m) => m.id === anchorId);
  return i < 0 ? 0 : messages.length - 1 - i;
}

/** Scroll a message into view and flash it. No-op if it isn't currently rendered
 *  (it may sit in a page the timeline hasn't loaded). */
export function jumpToMessage(roomId: string, messageId: string, prefix = "msg"): void {
  const el = document.getElementById(messageDomId(roomId, messageId, prefix));
  if (!el) return;
  el.scrollIntoView({ block: "center", behavior: "smooth" });
  el.classList.add("ring-2", "ring-accent", "rounded");
  setTimeout(() => el.classList.remove("ring-2", "ring-accent", "rounded"), 1200);
}
