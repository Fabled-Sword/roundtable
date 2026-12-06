import raw from "../assets/emoji-data.json";

export interface UnicodeEmoji {
  e: string; // the emoji glyph
  n: string; // lowercased unicode name (search key)
}

export const ALL_EMOJI = raw as UnicodeEmoji[];

// A small curated default set surfaced when the picker has no query.
export const COMMON_EMOJI = [
  "👍", "👎", "❤️", "🔥", "🎉", "😂", "😅", "🥳", "😍", "🤔",
  "👀", "🙏", "💯", "✅", "❌", "🚀", "⭐", "💡", "👏", "🤝",
];

// Substring match over names; prefers names that start with the query.
export function searchEmoji(query: string, limit = 48): UnicodeEmoji[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  const starts: UnicodeEmoji[] = [];
  const contains: UnicodeEmoji[] = [];
  for (const item of ALL_EMOJI) {
    const i = item.n.indexOf(q);
    if (i === 0) starts.push(item);
    else if (i > 0) contains.push(item);
    if (starts.length >= limit) break;
  }
  return [...starts, ...contains].slice(0, limit);
}
