import { describe, expect, it } from "vitest";
import type { ChatRoom } from "../../api/chat";
import { byPlace } from "../roomOrder";

// What order the sidebar's channels come out in. A wrong answer here renders a
// perfectly ordinary-looking list, which is why it is worth asserting rather
// than eyeballing.

function room(name: string, position: number, pin?: number): ChatRoom {
  return {
    name,
    position,
    pinned: pin !== undefined,
    pin_order: pin ?? null,
  } as ChatRoom;
}

function names(rooms: ChatRoom[]): string[] {
  return [...rooms].sort(byPlace).map((r) => r.name ?? "");
}

describe("byPlace", () => {
  it("orders channels by the position an admin gave them, not by name", () => {
    expect(names([room("zulu", 1), room("alpha", 2), room("mike", 3)])).toEqual([
      "zulu",
      "alpha",
      "mike",
    ]);
  });

  it("floats a member's own pins above the arrangement, in their pin order", () => {
    const rooms = [room("first", 1), room("last", 9, 1), room("middle", 5, 0)];
    expect(names(rooms)).toEqual(["middle", "last", "first"]);
  });

  it("falls back to name when two rooms share a position", () => {
    // Routine, not exotic: every space numbers its own channels from 1, so the
    // first channel of two different spaces both sit at 1.
    expect(names([room("beta", 1), room("alpha", 1)])).toEqual(["alpha", "beta"]);
  });

  it("is case-insensitive on that tiebreak", () => {
    expect(names([room("Beta", 1), room("alpha", 1)])).toEqual(["alpha", "Beta"]);
  });
});
