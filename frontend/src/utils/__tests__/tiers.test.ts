import { describe, expect, it } from "vitest";
import { isTiered, tierNumeral, tierTitle } from "../tiers";

describe("tierNumeral", () => {
  it("writes the numerals a ladder actually reaches", () => {
    expect(tierNumeral(1)).toBe("I");
    expect(tierNumeral(4)).toBe("IV");
    expect(tierNumeral(9)).toBe("IX");
    expect(tierNumeral(12)).toBe("XII");
  });

  it("is empty below the first tier", () => {
    expect(tierNumeral(0)).toBe("");
    expect(tierNumeral(null)).toBe("");
  });
});

describe("isTiered", () => {
  it("marks a rung of a ladder but not a one-off or a one-rung track", () => {
    expect(isTiered({ tier: 2, tier_count: 9 })).toBe(true);
    expect(isTiered({ tier: null, tier_count: null })).toBe(false);
    expect(isTiered({ tier: 1, tier_count: 1 })).toBe(false);
    expect(tierTitle({ tier: 3, tier_count: 9 })).toBe("Tier 3 of 9");
  });
});
