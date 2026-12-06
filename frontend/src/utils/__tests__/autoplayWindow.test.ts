import { describe, it, expect } from "vitest";
import { autoplays, AUTOPLAY_WINDOW } from "../autoplayWindow";

/** Indices that autoplay, for a transcript of [total] messages. */
const playing = (total: number, reducedMotion = false) =>
  Array.from({ length: total }, (_, i) => i).filter((i) => autoplays(i, total, reducedMotion));

describe("autoplays", () => {
  it("plays the newest ten and nothing older", () => {
    // 30 messages: the tail ten (20..29) move, the twenty above them wait.
    expect(playing(30)).toEqual([20, 21, 22, 23, 24, 25, 26, 27, 28, 29]);
  });

  it("plays everything when the transcript is shorter than the window", () => {
    expect(playing(4)).toEqual([0, 1, 2, 3]);
  });

  it("plays nothing in an empty transcript", () => {
    expect(playing(0)).toEqual([]);
  });

  // The boundary the whole rule turns on, pinned from both sides so an
  // off-by-one cannot pass: at exactly ten, everything moves; at eleven, the
  // oldest one stops and the rest carry on.
  it("plays all ten at exactly the window", () => {
    expect(playing(AUTOPLAY_WINDOW)).toHaveLength(AUTOPLAY_WINDOW);
  });

  it("drops the oldest the moment the transcript passes the window", () => {
    const at11 = playing(AUTOPLAY_WINDOW + 1);
    expect(at11).toHaveLength(AUTOPLAY_WINDOW);
    expect(at11).not.toContain(0);
    expect(at11[0]).toBe(1);
  });

  it("counts from the newest end, not the oldest", () => {
    // The distinguishing case: were the window measured from the top, index 0
    // would play in a long transcript and the newest message would not.
    expect(autoplays(0, 50)).toBe(false);
    expect(autoplays(49, 50)).toBe(true);
  });
});

describe("reduced motion", () => {
  it("stops everything, including the newest message", () => {
    expect(playing(30, true)).toEqual([]);
    expect(autoplays(29, 30, true)).toBe(false);
  });

  it("stops everything in a transcript shorter than the window too", () => {
    // The case a "shrink the window" implementation would get wrong: with three
    // messages there is no window left to shrink, so only an explicit off
    // switch answers false here.
    expect(playing(3, true)).toEqual([]);
  });
});

describe("indices that do not describe the transcript", () => {
  it("answers false rather than guessing", () => {
    expect(autoplays(-1, 10)).toBe(false);
    expect(autoplays(10, 10)).toBe(false); // past the end
    expect(autoplays(0, 0)).toBe(false);
    expect(autoplays(0, -5)).toBe(false);
    expect(autoplays(1.5, 10)).toBe(false);
    expect(autoplays(Number.NaN, 10)).toBe(false);
  });
});
