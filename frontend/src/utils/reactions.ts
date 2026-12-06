import type { ReactionSummary } from "../api/posts";
import type { ReactionEvent } from "../composables/useRealtime";

/**
 * Fold a live reaction frame into the summary a client is already showing.
 *
 * The frame deliberately carries counts and no `you`: it is one payload sent to
 * a whole room, and `you` is a different answer for each person in it. So the
 * counts come from the server (authoritative — two people can react between our
 * renders) and the flags come from what we already had, with one exception: if
 * WE are the actor, the toggled emoji takes its flag from the frame. That
 * exception is what makes a second tab, or the same account on a phone, land in
 * the right state instead of showing a reaction it doesn't think it made.
 */
export function applyReactionFrame(
  current: ReactionSummary[],
  frame: ReactionEvent,
  selfId: string | null,
): ReactionSummary[] {
  const mine = new Map(current.map((r) => [r.emoji, r.you]));
  const isActor = selfId !== null && frame.user_id === selfId;
  return frame.reactions.map((r) => ({
    emoji: r.emoji,
    count: r.count,
    you: isActor && r.emoji === frame.emoji ? frame.reacted : (mine.get(r.emoji) ?? false),
  }));
}
