import { describe, expect, it } from "vitest";
import { canLeave } from "../roomLeave";

// The four kinds of room, and which two you can walk out of. The server refuses
// the other two, so a wrong answer here shows a button that can only ever fail.

describe("canLeave", () => {
  it("lets you leave a DM or a room you were named into", () => {
    expect(canLeave({ auto_join: false, group_id: null })).toBe(true);
  });

  it("refuses an everyone-room — the exit there is the notify level", () => {
    expect(canLeave({ auto_join: true, group_id: null })).toBe(false);
  });

  it("refuses a space's channel — the exit there is leaving the space", () => {
    expect(canLeave({ auto_join: false, group_id: "space-1" })).toBe(false);
  });

  it("refuses a space's everyone-channel, which is both at once", () => {
    expect(canLeave({ auto_join: true, group_id: "space-1" })).toBe(false);
  });
});
