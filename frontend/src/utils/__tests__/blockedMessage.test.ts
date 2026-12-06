import { describe, expect, it } from "vitest";
import { maskBlocked } from "../blockedMessage";
import type { ChatMessage } from "../../api/chat";

// This runs on LIVE messages only — a realtime frame is one payload broadcast to
// the whole room, so it is the one thing the server cannot filter per viewer.
// Every case here is a field that would otherwise carry the blocked member into
// a surface the viewer already asked to be rid of them in.

function message(over: Partial<ChatMessage> = {}): ChatMessage {
  return {
    id: "m1",
    room_id: "r1",
    author: { id: "u2", display_name: "Boris", handle: "boris", avatar_path: null },
    body_html: "<p>something</p>",
    removed: false,
    reactions: [{ emoji: "👍", count: 2, you: false }],
    edited: false,
    created_at: "2026-08-18T00:00:00+00:00",
    reply_to: null,
    pinned: false,
    pin_pending: false,
    pin_starts_at: null,
    pin_expires_at: null,
    poll: null,
    reply_count: 0,
    blocked: false,
    ...over,
  } as ChatMessage;
}

describe("maskBlocked", () => {
  it("keeps the message in the timeline rather than dropping it", () => {
    // A gap would leave the replies around it reading as non-sequiturs.
    const masked = maskBlocked(message());
    expect(masked.id).toBe("m1");
    expect(masked.room_id).toBe("r1");
    expect(masked.created_at).toBe("2026-08-18T00:00:00+00:00");
    expect(masked.blocked).toBe(true);
  });

  it("drops the words", () => {
    expect(maskBlocked(message()).body_html).toBe("");
  });

  it("drops the name and picture too", () => {
    // "Blocked message" over their face delivers the person several times a
    // screen, which is the thing being avoided.
    expect(maskBlocked(message()).author).toBeNull();
  });

  it("drops their reactions", () => {
    expect(maskBlocked(message()).reactions).toEqual([]);
  });

  it("drops a quoted excerpt, which would smuggle other words in", () => {
    const quoting = message({
      reply_to: { id: "m0", author: null, excerpt: "the words themselves", deleted: false },
    });
    expect(maskBlocked(quoting).reply_to).toBeNull();
  });

  it("drops a poll, so a blocked member cannot ask you something", () => {
    const asking = message({ poll: { id: "p1" } as unknown as ChatMessage["poll"] });
    expect(maskBlocked(asking).poll).toBeNull();
  });

  it("does not pin the room's attention to it", () => {
    const pinned = message({ pinned: true, pin_pending: true });
    const masked = maskBlocked(pinned);
    expect(masked.pinned).toBe(false);
    expect(masked.pin_pending).toBe(false);
  });

  it("reads as blocked rather than as deleted", () => {
    // Two different tombstones: "deleted" says a moderator acted and everyone
    // sees it; this one is personal and only this viewer sees it.
    expect(maskBlocked(message()).removed).toBe(false);
  });

  it("leaves the original untouched", () => {
    const original = message();
    maskBlocked(original);
    expect(original.body_html).toBe("<p>something</p>");
    expect(original.author).not.toBeNull();
  });
});
