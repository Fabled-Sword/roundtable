import { describe, expect, it } from "vitest";
import { handLine, refillIn } from "../goldStar";

describe("goldStar", () => {
  const now = Date.parse("2026-10-16T12:00:00Z");

  it("says when the next star comes back, rounding up", () => {
    expect(refillIn("2026-10-16T12:10:00Z", now)).toBe("in 10m");
    expect(refillIn("2026-10-16T14:30:00Z", now)).toBe("in 3h");
    expect(refillIn("2026-10-18T13:00:00Z", now)).toBe("in 3d");
  });

  it("names the hand, or the refill once it is empty", () => {
    const hand = { enabled: true, per_week: 3, left: 2, next_refill: null };
    expect(handLine(hand, now)).toBe("Give a gold star — 2 of 3 left this week");
    expect(handLine({ ...hand, left: 0, next_refill: "2026-10-16T13:00:00Z" }, now)).toBe(
      "No gold stars left — the next one comes back in 1h",
    );
  });
});
