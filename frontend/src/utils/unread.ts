/**
 * Where a member stopped reading, so the transcript can draw the line.
 *
 * The boundary is `last_read_at` from the ROOM LIST — captured before opening
 * the room, because opening marks it read. Ask afterwards and the only answer
 * available is "just now", which is the one answer that cannot draw a line.
 *
 * Pure on purpose: this is the whole rule, and it is the half worth testing.
 */
export interface UnreadCandidate {
  id: string;
  created_at: string;
  author?: { id: string } | null;
}

/**
 * The first message the member hasn't seen, or null when the line has no place.
 *
 * Their OWN messages never count. Sending marks a room read server-side, so a
 * boundary should never sit behind one — but a stale boundary plus this rule
 * beats "New messages" pointing at something they wrote themselves.
 *
 * A room with no boundary at all (never opened) returns null rather than the
 * first message: nothing was left off, and dropping someone at the top of a
 * long history on their first visit is not what "where you left off" means.
 */
export function firstUnreadId(
  messages: readonly UnreadCandidate[],
  boundary: string | null | undefined,
  selfId: string | null,
): string | null {
  if (!boundary) return null;
  const since = Date.parse(boundary);
  if (Number.isNaN(since)) return null;
  for (const m of messages) {
    if (m.author?.id && m.author.id === selfId) continue;
    if (Date.parse(m.created_at) > since) return m.id;
  }
  return null;
}
