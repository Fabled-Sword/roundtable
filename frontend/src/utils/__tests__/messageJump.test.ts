import { describe, it, expect } from "vitest";
import { countAfter, messageDomId } from "../messageJump";

const list = (...ids: string[]) => ids.map((id) => ({ id }));

describe("countAfter", () => {
  it("counts what arrived after the anchor, not the whole room", () => {
    expect(countAfter(list("a", "b", "c", "d"), "b")).toBe(2);
  });

  it("is zero when the anchor is still the newest", () => {
    expect(countAfter(list("a", "b"), "b")).toBe(0);
  });

  // The case a length-delta count gets wrong: "Load earlier" puts a page of
  // history in FRONT of the anchor, which is not news.
  it("ignores history prepended behind the anchor", () => {
    expect(countAfter(list("old1", "old2", "a", "b", "c"), "a")).toBe(2);
  });

  it("counts nothing without an anchor — the reader is at the end", () => {
    expect(countAfter(list("a", "b"), null)).toBe(0);
  });

  it("counts nothing when the anchor has fallen out of the window", () => {
    expect(countAfter(list("a", "b"), "gone")).toBe(0);
  });

  it("counts nothing in an empty room", () => {
    expect(countAfter([], "a")).toBe(0);
  });
});

describe("messageDomId", () => {
  it("namespaces by room so several panels can hold the same message", () => {
    expect(messageDomId("r1", "m1")).toBe("msg-r1-m1");
    expect(messageDomId("r1", "m1", "pinned")).toBe("pinned-r1-m1");
  });
});
