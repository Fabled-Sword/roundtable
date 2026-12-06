import { describe, expect, it } from "vitest";
import { applyReactionFrame } from "../reactions";
import type { ReactionEvent } from "../../composables/useRealtime";

// The frame is one payload sent to a whole room, so it cannot carry `you` —
// that is a different answer for every recipient. These tests pin the split:
// counts from the server, flags from what this client already knew, except when
// this client is the one who reacted.

const ME = "user-me";
const SOMEONE = "user-other";

function frame(over: Partial<ReactionEvent> = {}): ReactionEvent {
  return {
    type: "reaction",
    target_type: "message",
    target_id: "m1",
    emoji: "🔥",
    user_id: SOMEONE,
    reacted: true,
    reactions: [{ emoji: "🔥", count: 1 }],
    ...over,
  };
}

describe("applyReactionFrame", () => {
  it("keeps my flag on an emoji somebody else's frame also mentions", () => {
    const current = [{ emoji: "👍", count: 1, you: true }];
    const next = applyReactionFrame(
      current,
      frame({ reactions: [{ emoji: "👍", count: 2 }, { emoji: "🔥", count: 1 }] }),
      ME,
    );
    // Their 👍 raised the count; it is still MY 👍 too.
    expect(next).toEqual([
      { emoji: "👍", count: 2, you: true },
      { emoji: "🔥", count: 1, you: false },
    ]);
  });

  it("takes the flag from the frame when I am the one who reacted", () => {
    // The case that matters for a second tab: this client never called the
    // endpoint, so its own state can only come from the frame.
    const next = applyReactionFrame([], frame({ user_id: ME }), ME);
    expect(next).toEqual([{ emoji: "🔥", count: 1, you: true }]);
  });

  it("clears my flag when the frame is me taking it back", () => {
    const current = [{ emoji: "🔥", count: 2, you: true }];
    const next = applyReactionFrame(
      current,
      frame({ user_id: ME, reacted: false, reactions: [{ emoji: "🔥", count: 1 }] }),
      ME,
    );
    expect(next).toEqual([{ emoji: "🔥", count: 1, you: false }]);
  });

  it("trusts the frame's counts over its own, and drops what the frame no longer lists", () => {
    // Two people can react between our renders, and the last one out removes
    // the emoji entirely — the frame is the authority on both.
    const current = [
      { emoji: "👍", count: 9, you: false },
      { emoji: "🎉", count: 1, you: true },
    ];
    const next = applyReactionFrame(current, frame({ reactions: [{ emoji: "👍", count: 3 }] }), ME);
    expect(next).toEqual([{ emoji: "👍", count: 3, you: false }]);
  });

  it("treats a signed-out viewer as nobody's actor", () => {
    const next = applyReactionFrame([], frame({ user_id: SOMEONE }), null);
    expect(next).toEqual([{ emoji: "🔥", count: 1, you: false }]);
  });
});
