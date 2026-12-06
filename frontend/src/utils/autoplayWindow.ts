/**
 * Which messages in a transcript are allowed to animate on their own.
 *
 * Beside messageGroups.ts and for the same reason: both clients ask this
 * question of every message and must not answer it differently. A GIF that
 * plays by itself on the web and sits still on the phone is the same room
 * behaving two ways, and the one thing being bounded here — how many
 * animations run at once — is a property of the reader's device, not of the
 * platform.
 *
 * Structurally this needs nothing from the wire model: an index, a count, and
 * whether the reader has asked for less motion. That is deliberate — the rule
 * is about POSITION in the transcript, so it can be tested without a message.
 */

/**
 * How many of the newest messages animate without being asked.
 *
 * Ten. The choice was between a recency time limit and a number of messages.
 * A count is the better of the two axes, and the reason is worth keeping
 * because a time window looks equally reasonable until you price it:
 *
 * * In a busy room, ten minutes can be two hundred messages — two hundred
 *   animations decoding at once, which is precisely the thing being bounded.
 * * In a quiet room, the newest message could be two days old, and a time
 *   window would then autoplay NOTHING. That is the worst case of the two,
 *   because someone looking at a two-day-old GIF has scrolled to it on
 *   purpose.
 *
 * A count is flat under both. It says what it means: at most ten.
 */
export const AUTOPLAY_WINDOW = 10;

/**
 * Whether the message at [index] of [total] plays without being asked.
 *
 * Newest-first is not the order a transcript is stored in — the newest message
 * is the LAST one — so the window is the tail, and the arithmetic is here
 * rather than at each call site where an off-by-one would be invisible.
 *
 * [reducedMotion] switches the whole thing off rather than shrinking it.
 * Someone who asked their operating system to stop animations has asked, and
 * "we honour that for all but the newest ten" is not honouring it. Every GIF
 * then carries its badge and waits to be pressed, which is the same affordance
 * everyone else gets on older messages — no separate degraded mode to design.
 *
 * A [total] that does not describe [index] (negative, non-integer, or short)
 * answers false. This is read during render, and the honest failure for a
 * question about motion is stillness.
 */
export function autoplays(index: number, total: number, reducedMotion = false): boolean {
  if (reducedMotion) return false;
  if (!Number.isInteger(index) || !Number.isInteger(total)) return false;
  if (index < 0 || index >= total) return false;
  return index >= total - AUTOPLAY_WINDOW;
}
