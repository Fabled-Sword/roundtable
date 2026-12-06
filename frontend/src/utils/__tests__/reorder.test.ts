import { describe, expect, it } from "vitest";
import { moveBy, moveTo, sameOrder } from "../reorder";

// The two directions are genuinely different code paths once you remove the
// dragged item before inserting it, which is why both are asserted rather than
// one being assumed to imply the other.

const list = ["a", "b", "c", "d"];

describe("moveTo", () => {
  it("moves an item down onto the row it was dropped on", () => {
    expect(moveTo(list, "a", "c")).toEqual(["b", "c", "a", "d"]);
  });

  it("moves an item up onto the row it was dropped on", () => {
    expect(moveTo(list, "d", "b")).toEqual(["a", "d", "b", "c"]);
  });

  it("treats a drop on itself as nothing happening", () => {
    expect(moveTo(list, "b", "b")).toEqual(list);
  });

  it("leaves the list alone when an id is not in it", () => {
    expect(moveTo(list, "z", "b")).toEqual(list);
    expect(moveTo(list, "b", "z")).toEqual(list);
  });

  it("does not mutate the list it was given", () => {
    const original = [...list];
    moveTo(list, "a", "d");
    expect(list).toEqual(original);
  });
});

describe("moveBy", () => {
  it("steps one place in each direction", () => {
    expect(moveBy(list, "c", -1)).toEqual(["a", "c", "b", "d"]);
    expect(moveBy(list, "b", 1)).toEqual(["a", "c", "b", "d"]);
  });

  it("clamps at the ends rather than wrapping around", () => {
    // Pressing Up on the first row should do nothing at all — not send it to
    // the bottom, which is the surprise a wrap would deliver.
    expect(moveBy(list, "a", -1)).toEqual(list);
    expect(moveBy(list, "d", 1)).toEqual(list);
  });

  it("accepts a jump larger than the distance to the end", () => {
    expect(moveBy(list, "d", -10)).toEqual(["d", "a", "b", "c"]);
  });
});

describe("sameOrder", () => {
  it("recognises an order that did not change, so no write is sent", () => {
    expect(sameOrder(list, ["a", "b", "c", "d"])).toBe(true);
    expect(sameOrder(list, ["a", "c", "b", "d"])).toBe(false);
    expect(sameOrder(list, ["a", "b", "c"])).toBe(false);
  });
});
