import { describe, it, expect, beforeEach } from "vitest";
import { quickReactions, recordReactionUse, recentTokens, QUICK_SLOTS } from "../reactionQuick";

/**
 * The rule behind the quick reaction row AND the picker's "Recent" — one list,
 * shared. The phone answers these the same way; see
 * app/src/main/java/com/fabledsword/roundtable/emoji/QuickReactionRules.kt.
 */
describe("reactionQuick", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("offers a full row on a fresh install", () => {
    expect(quickReactions()).toHaveLength(QUICK_SLOTS);
  });

  // Six, on web and phone alike.
  it("is six slots, per the recorded decision", () => {
    expect(QUICK_SLOTS).toBe(6);
  });

  it("puts what you reached for last at the front, and pads behind it", () => {
    recordReactionUse("🦆");
    const row = quickReactions();
    expect(row[0]).toBe("🦆");
    expect(row).toHaveLength(QUICK_SLOTS);
  });

  // Otherwise a default that is ALSO a favourite takes two slots and squeezes a
  // real one off the end.
  it("never repeats a token that is also a default", () => {
    recordReactionUse("🔥");
    const row = quickReactions();
    expect(new Set(row).size).toBe(row.length);
  });

  it("promotes a repeat rather than duplicating it", () => {
    recordReactionUse("🦆");
    recordReactionUse("🧀");
    recordReactionUse("🦆");
    expect(recentTokens().slice(0, 2)).toEqual(["🦆", "🧀"]);
  });

  it("ranks a custom emoji like any other token", () => {
    recordReactionUse(":partyblob:");
    expect(quickReactions()[0]).toBe(":partyblob:");
  });

  // The tail is what the row falls back to, so it outlives the six on screen —
  // one odd reaction must not permanently evict a habit.
  it("remembers deeper than the row it feeds", () => {
    for (let i = 0; i < 12; i++) recordReactionUse(`e${i}`);
    expect(recentTokens().length).toBeGreaterThan(QUICK_SLOTS);
  });

  it("caps the history rather than growing forever", () => {
    for (let i = 0; i < 200; i++) recordReactionUse(`e${i}`);
    expect(recentTokens().length).toBeLessThanOrEqual(24);
  });

  it("ignores an empty token", () => {
    recordReactionUse("");
    expect(recentTokens()).toEqual([]);
  });

  // The picker wrote here before the two memories were merged, so an existing
  // member's history carries straight over instead of starting empty.
  it("reads the picker's existing key, so old recents survive the merge", () => {
    localStorage.setItem("rt_emoji_recents", JSON.stringify(["🐝"]));
    expect(quickReactions()[0]).toBe("🐝");
  });
});
