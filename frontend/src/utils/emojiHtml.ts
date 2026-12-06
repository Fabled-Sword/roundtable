import type { CustomEmoji } from "../api/emoji";

// Replace :shortcode: tokens in rendered body HTML with the custom emoji image.
// Only known shortcodes are substituted (unknown :text: is left untouched), so
// a deleted emoji degrades back to its shortcode and content added before an
// emoji existed still picks it up — resolution is dynamic, client-side.
const TOKEN_RE = /:([a-z0-9_]{2,30}):/g;

export function substituteEmoji(html: string, byShortcode: Map<string, CustomEmoji>): string {
  if (!html || byShortcode.size === 0) return html;
  return html.replace(TOKEN_RE, (match, code) => {
    const e = byShortcode.get(code);
    if (!e) return match;
    return `<img class="rt-emoji" src="${e.url}" alt=":${code}:" title=":${code}:" draggable="false">`;
  });
}

// How many emoji a message may be and still render large. Small on purpose: the
// point is a single expressive reply, and past a handful a jumbo row is a wall
// rather than a gesture. Mirrors JUMBO_MAX in the Android client.
const JUMBO_MAX = 5;

// Emoji-ish code points that EXTEND the emoji before them rather than being one
// of their own: the zero-width joiner, both variation selectors, and the skin
// tone modifiers. Without this a skin-toned wave counts as two.
const EXTENDER = /[\u200D\uFE0E\uFE0F\u{1F3FB}-\u{1F3FF}]/u;
// A standalone emoji: any Extended_Pictographic, a regional indicator (flags
// come in pairs), or a combining keycap.
const EMOJI = /[\p{Extended_Pictographic}\u{1F1E6}-\u{1F1FF}\u20E3]/u;
const REGIONAL = /[\u{1F1E6}-\u{1F1FF}]/u;

/**
 * How many emoji `text` is, if it is emoji and nothing else — otherwise null.
 *
 * This is the "sending an emoji as the whole message" case: an emoji-only
 * message renders large. Whitespace doesn't count against it; a single letter
 * does, and so does an UNKNOWN :shortcode:, which renders as its own text and
 * therefore makes the message text rather than emoji.
 */
export function jumboEmojiCount(text: string, byShortcode: Map<string, CustomEmoji>): number | null {
  let count = 0;
  const rest = text.replace(TOKEN_RE, (match, code: string) => {
    if (!byShortcode.has(code)) return match;
    count += 1;
    return "";
  });
  let afterJoiner = false;
  let regionals = 0;
  for (const ch of rest) {
    if (!ch.trim()) {
      afterJoiner = false;
      continue;
    }
    if (!EMOJI.test(ch) && !EXTENDER.test(ch)) return null;
    if (EXTENDER.test(ch)) {
      // A joiner or modifier extends the emoji before it. Without this a
      // skin-toned wave is two things and a family is four.
      afterJoiner = ch === "\u200D";
    } else if (afterJoiner) {
      // The half after a ZWJ belongs to the emoji that started before it.
      afterJoiner = false;
    } else if (REGIONAL.test(ch)) {
      // A flag is a PAIR of regional indicators — count every other one.
      regionals += 1;
      if (regionals % 2 === 1) count += 1;
    } else {
      count += 1;
    }
  }
  return count >= 1 && count <= JUMBO_MAX ? count : null;
}

/** Plain text of rendered body HTML — what the jumbo test has to run against,
 *  since a body arrives wrapped in tags. */
export function bodyText(html: string): string {
  const el = document.createElement("div");
  el.innerHTML = html;
  return el.textContent ?? "";
}
