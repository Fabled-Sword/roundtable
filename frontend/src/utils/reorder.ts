/**
 * Moving one thing in a list, without the off-by-ones.
 *
 * Reordering reads as trivial until you write it twice: dragging DOWN past a
 * neighbour and dragging UP past the same neighbour are not the same splice,
 * because removing the dragged item first shifts every index after it. Both
 * surfaces that let somebody arrange rooms — a space's page and the admin Rooms
 * tab — need the same answer, and an order that is wrong by one looks exactly
 * like an order that is right.
 *
 * These work on ids rather than objects, because that is what the server takes:
 * `apply_room_order` rewrites a whole list of ids in one write.
 */

/**
 * `ids` with `id` moved to where `target` currently sits.
 *
 * The drop case. Returns the list unchanged when either id is unknown or when
 * they are the same — a drop on yourself is a click, not an instruction.
 */
export function moveTo(ids: string[], id: string, target: string): string[] {
  const from = ids.indexOf(id);
  const to = ids.indexOf(target);
  if (from < 0 || to < 0 || from === to) return ids;
  const next = [...ids];
  next.splice(from, 1);
  // Spliced AFTER the removal, so `to` is already the index the target has
  // settled into — which is why this needs no direction-dependent ±1.
  next.splice(to, 0, id);
  return next;
}

/**
 * `ids` with `id` moved `delta` places.
 *
 * The keyboard case: ±1 from an arrow key. Clamped rather than wrapped — a
 * channel that jumps from the top of the list to the bottom because somebody
 * pressed Up once too often is a surprise, not a shortcut.
 */
export function moveBy(ids: string[], id: string, delta: number): string[] {
  const from = ids.indexOf(id);
  if (from < 0) return ids;
  const to = Math.min(ids.length - 1, Math.max(0, from + delta));
  if (to === from) return ids;
  const next = [...ids];
  next.splice(from, 1);
  next.splice(to, 0, id);
  return next;
}

/** Whether two id lists say the same thing, so a no-op drag skips the write. */
export function sameOrder(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((id, i) => id === b[i]);
}
