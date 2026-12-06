import { describe, it, expect } from "vitest";
import { shouldWarn, DEFAULT_WARN_PERCENT } from "../diskWarning";

describe("shouldWarn", () => {
  it("stays quiet below the threshold", () => {
    expect(shouldWarn(79, 80)).toBe(false);
    expect(shouldWarn(0, 80)).toBe(false);
  });

  it("warns at exactly the number the operator typed", () => {
    // The boundary, and the reason it is `>=`. A bar that stays calm at the
    // figure somebody set reads as broken rather than as precise.
    expect(shouldWarn(80, 80)).toBe(true);
  });

  it("warns above it", () => {
    expect(shouldWarn(81, 80)).toBe(true);
    expect(shouldWarn(100, 80)).toBe(true);
  });

  it("follows the threshold rather than a constant", () => {
    // The whole point of making it a setting: the same disk answers differently
    // depending on the box it is. 85% is fine on 15 TB and not on a 32 GB VPS.
    expect(shouldWarn(85, 90)).toBe(false);
    expect(shouldWarn(85, 70)).toBe(true);
  });
});

describe("the off switch", () => {
  it("never warns at zero, however full the disk is", () => {
    expect(shouldWarn(99, 0)).toBe(false);
    expect(shouldWarn(100, 0)).toBe(false);
  });

  it("treats a negative threshold as off rather than as always", () => {
    // A naive `used >= threshold` would make -1 warn on every disk, which is
    // the opposite of what somebody typing a nonsense number wants.
    expect(shouldWarn(1, -1)).toBe(false);
  });
});

describe("a disk that could not be measured", () => {
  it("does not warn", () => {
    // "How full is a disk I could not stat" does not answer "very". The card
    // reports the measurement failure on its own line.
    expect(shouldWarn(Number.NaN, 80)).toBe(false);
    expect(shouldWarn(Number.POSITIVE_INFINITY, 80)).toBe(false);
    expect(shouldWarn(50, Number.NaN)).toBe(false);
  });
});

describe("the default", () => {
  it("is the operator's 80", () => {
    // Mirrors the column default. A card rendering before settings arrive must
    // not briefly warn about a disk that is fine.
    expect(DEFAULT_WARN_PERCENT).toBe(80);
    expect(shouldWarn(79, DEFAULT_WARN_PERCENT)).toBe(false);
    expect(shouldWarn(80, DEFAULT_WARN_PERCENT)).toBe(true);
  });
});
