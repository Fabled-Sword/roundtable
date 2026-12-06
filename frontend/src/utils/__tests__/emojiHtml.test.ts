import { describe, expect, it } from "vitest";
import { jumboEmojiCount } from "../emojiHtml";
import type { CustomEmoji } from "../../api/emoji";

// An emoji-only message renders large — "sending an emoji as the whole message
// and seeing it large". Must agree with the Android
// client's jumboEmojiCount, or the same message looks deliberate on one and
// accidental on the other.
const registry = new Map<string, CustomEmoji>([
  ["partyblob", { id: "1", shortcode: "partyblob", name: "party", url: "/media/e/p.webp", animated: false }],
]);

describe("jumboEmojiCount", () => {
  it("counts a lone emoji", () => {
    expect(jumboEmojiCount("🎉", registry)).toBe(1);
  });

  it("ignores whitespace between emoji", () => {
    expect(jumboEmojiCount(" 🎉  🔥\n👍 ", registry)).toBe(3);
  });

  it("counts a known shortcode as one emoji", () => {
    expect(jumboEmojiCount(":partyblob: 🎉", registry)).toBe(2);
  });

  // It renders as its own text, so the message is text — not emoji-only.
  it("rejects an unknown shortcode", () => {
    expect(jumboEmojiCount(":nosuchthing:", registry)).toBeNull();
  });

  it("rejects anything with letters", () => {
    expect(jumboEmojiCount("🎉 nice", registry)).toBeNull();
    expect(jumboEmojiCount("a", registry)).toBeNull();
  });

  // The reason for iterating code points rather than UTF-16 units: a skin-toned
  // wave is ONE emoji (base + modifier), a family is one joined by ZWJ.
  it("treats modifiers and ZWJ sequences as one emoji", () => {
    expect(jumboEmojiCount("👋🏽", registry)).toBe(1);
    expect(jumboEmojiCount("👩‍👩‍👧‍👦", registry)).toBe(1);
  });

  // Past a handful it's a wall rather than a gesture.
  it("falls back past the cap", () => {
    expect(jumboEmojiCount("🎉🎉🎉🎉🎉", registry)).toBe(5);
    expect(jumboEmojiCount("🎉🎉🎉🎉🎉🎉", registry)).toBeNull();
  });

  // A flag is a PAIR of regional indicators, so a naive count says two.
  it("counts a flag as one emoji", () => {
    expect(jumboEmojiCount("🇬🇧", registry)).toBe(1);
    expect(jumboEmojiCount("🇬🇧🇯🇵", registry)).toBe(2);
  });

  it("rejects empty and whitespace-only bodies", () => {
    expect(jumboEmojiCount("", registry)).toBeNull();
    expect(jumboEmojiCount("   ", registry)).toBeNull();
  });
});
