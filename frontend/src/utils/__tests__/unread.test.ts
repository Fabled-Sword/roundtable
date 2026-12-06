import { describe, expect, it } from "vitest";
import { firstUnreadId } from "../unread";

// Where the "New messages" line goes. Every case here is one a busy channel
// produces on an ordinary day, and getting any of them wrong puts the line
// somewhere that quietly lies about what you have read.

const ME = "me";
const THEM = "them";

function msg(id: string, at: string, author = THEM) {
  return { id, created_at: at, author: { id: author } };
}

const timeline = [
  msg("a", "2026-08-16T10:00:00Z"),
  msg("b", "2026-08-16T11:00:00Z"),
  msg("c", "2026-08-16T12:00:00Z"),
];

describe("firstUnreadId", () => {
  it("points at the first message newer than where you stopped", () => {
    expect(firstUnreadId(timeline, "2026-08-16T10:30:00Z", ME)).toBe("b");
  });

  it("has no place for the line when everything is older", () => {
    expect(firstUnreadId(timeline, "2026-08-16T23:00:00Z", ME)).toBeNull();
  });

  it("puts the line at the top when the whole page is new", () => {
    expect(firstUnreadId(timeline, "2026-08-16T09:00:00Z", ME)).toBe("a");
  });

  it("treats a message exactly on the boundary as read", () => {
    // The server writes last_read_at from the message it just delivered, so an
    // equal timestamp means that one WAS read. Strictly-newer or the line lands
    // one message too early every time you return to a room.
    expect(firstUnreadId(timeline, "2026-08-16T11:00:00Z", ME)).toBe("c");
  });

  it("never points at something you wrote yourself", () => {
    const withMine = [
      msg("a", "2026-08-16T10:00:00Z"),
      msg("mine", "2026-08-16T11:00:00Z", ME),
      msg("c", "2026-08-16T12:00:00Z"),
    ];
    expect(firstUnreadId(withMine, "2026-08-16T10:30:00Z", ME)).toBe("c");
  });

  it("draws nothing for a room never opened", () => {
    // Not the first message: nothing was left off, and opening at the top of a
    // long history is not what "where you left off" means.
    expect(firstUnreadId(timeline, null, ME)).toBeNull();
    expect(firstUnreadId(timeline, undefined, ME)).toBeNull();
  });

  it("draws nothing rather than guessing at an unparseable boundary", () => {
    expect(firstUnreadId(timeline, "not a date", ME)).toBeNull();
  });

  it("handles an empty room", () => {
    expect(firstUnreadId([], "2026-08-16T10:00:00Z", ME)).toBeNull();
  });
});
