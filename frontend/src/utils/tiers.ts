// How a badge's tier reads. A track is one thing measured over time with a
// ladder of tiers (server: engagement/badges.py); a member is shown their
// highest tier once, marked with a small numeral rather than a different badge
// per rung.

const NUMERALS: [number, string][] = [
  [10, "X"],
  [9, "IX"],
  [5, "V"],
  [4, "IV"],
  [1, "I"],
];

/** 1 → "I", 4 → "IV", 9 → "IX", 12 → "XII". Empty for anything below 1. */
export function tierNumeral(tier: number | null | undefined): string {
  let n = Math.floor(tier ?? 0);
  let out = "";
  for (const [value, glyph] of NUMERALS) {
    while (n >= value) {
      out += glyph;
      n -= value;
    }
  }
  return out;
}

/** Whether a badge carries a tier worth marking — a rung of a ladder, not a
 *  one-off. A one-rung track has nothing to climb, so it is unmarked too. */
export function isTiered(b: { tier?: number | null; tier_count?: number | null }): boolean {
  return !!b.tier && (b.tier_count ?? 0) > 1;
}

/** "Tier 3 of 9", for a title or an accessible label. */
export function tierTitle(b: { tier?: number | null; tier_count?: number | null }): string {
  return isTiered(b) ? `Tier ${b.tier} of ${b.tier_count}` : "";
}
