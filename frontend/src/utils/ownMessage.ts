/**
 * Finding the last thing the viewer said in a room.
 *
 * Two surfaces ask the same question and must not answer it differently: the
 * "Seen" caption hangs off the viewer's newest message, and ↑ in an empty
 * composer rewrites it. A second walker would eventually disagree with the
 * first — and the disagreement would read as ↑ editing a message that isn't the
 * one wearing the receipt.
 *
 * Structurally typed rather than importing the wire model, so the rule can be
 * tested without one.
 */
export interface OwnCandidate {
  id: string;
  /** Soft-deleted. A tombstone is still in the list and is not editable. */
  removed?: boolean;
  author?: { id: string } | null;
}

/**
 * The viewer's most recent message still standing, or null.
 *
 * [messages] is oldest-first, as the web transcript holds it, so this walks
 * backwards. Returns the message rather than its id — the caller usually wants
 * both, and looking it up again by id is how the two drift apart.
 */
export function lastOwnMessage<T extends OwnCandidate>(
  messages: readonly T[],
  selfId: string | null,
): T | null {
  if (!selfId) return null;
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i];
    if (!m.removed && m.author?.id === selfId) return m;
  }
  return null;
}
