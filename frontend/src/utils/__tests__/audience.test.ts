import { describe, expect, it } from "vitest";
import type { RoleBadgeData } from "../../api/roles";
import { audienceKind, audienceLabel } from "../audience";

// Two booleans-worth of state describing three genuinely different kinds of
// room. The failure mode worth testing is the one that reads as "Everyone" when
// it isn't — a chip that quietly widens a room is indistinguishable from a
// correct one until somebody notices they can see it.

const roles: RoleBadgeData[] = [
  { id: "mod", name: "Moderator", color: "#B44", position: 10 },
  { id: "cur", name: "Curator", color: "#4B4", position: 5 },
];

describe("audienceKind", () => {
  it("separates the three kinds", () => {
    expect(audienceKind(true, [])).toBe("everyone");
    expect(audienceKind(true, ["mod"])).toBe("roles");
    expect(audienceKind(false, [])).toBe("chosen");
  });

  it("calls a hand-managed room hand-managed even if stale roles cling to it", () => {
    // auto_join is the switch; roles only narrow it. Reading the roles first
    // would describe a room by a rule that is not in force.
    expect(audienceKind(false, ["mod", "cur"])).toBe("chosen");
  });
});

describe("audienceLabel", () => {
  it("names the roles in badge order, not the order they were picked", () => {
    expect(audienceLabel(true, ["cur", "mod"], roles)).toBe("Moderator, Curator");
  });

  it("says Everyone only when the room really is open to everyone", () => {
    expect(audienceLabel(true, [], roles)).toBe("Everyone");
  });

  it("says Chosen members for a hand-managed room", () => {
    expect(audienceLabel(false, [], roles)).toBe("Chosen members");
  });

  it("never falls back to Everyone when a named role is missing", () => {
    // The one wrong answer that matters: a chip reading "Everyone" on a room
    // that is not open to everyone.
    expect(audienceLabel(true, ["ghost"], roles)).toBe("Selected roles");
  });
});
