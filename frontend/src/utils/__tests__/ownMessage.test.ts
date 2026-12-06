import { describe, it, expect } from "vitest";
import { lastOwnMessage } from "../ownMessage";

const msg = (id: string, authorId: string | null, removed = false) => ({
  id,
  removed,
  author: authorId ? { id: authorId } : null,
});

describe("lastOwnMessage", () => {
  it("finds the newest of the viewer's own, not the newest overall", () => {
    const list = [msg("a", "ana"), msg("b", "boris"), msg("c", "ana"), msg("d", "boris")];
    expect(lastOwnMessage(list, "ana")?.id).toBe("c");
  });

  it("walks past a tombstone — a deleted message is not one you can rewrite", () => {
    const list = [msg("a", "ana"), msg("b", "ana", true)];
    expect(lastOwnMessage(list, "ana")?.id).toBe("a");
  });

  it("is null when the viewer has said nothing here", () => {
    expect(lastOwnMessage([msg("a", "boris")], "ana")).toBeNull();
  });

  it("is null in an empty room", () => {
    expect(lastOwnMessage([], "ana")).toBeNull();
  });

  // A logged-out reader has no last message, and `undefined === undefined` on a
  // system message's absent author would otherwise hand them somebody else's.
  it("is null when there is no viewer", () => {
    expect(lastOwnMessage([msg("a", null)], null)).toBeNull();
  });
});
