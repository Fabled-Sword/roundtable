/**
 * Text that is legible on a tint of its own colour.
 *
 * A chip painted `bg-accent/15 text-accent` looks harmonious and is close to
 * illegible: a 15% tint of a hue sits near the surface under it, so the hue as
 * text on top has nowhere to go. Measured on this palette, the raw hue on its
 * own tint landed between 1.45:1 (warning, light theme) and 4.37:1 (teal, dark)
 * against WCAG AA's 4.5:1 for text.
 *
 * The fix is the house `-fg` token: the hue mixed toward the theme's ink until
 * it clears the floor. Toward the ink, not toward white — the ink inverts with
 * the theme, so the same rule lightens the hue in dark and deepens it in light.
 * Do not reach for a heavier tint instead: on the dark palette that moves the
 * chip toward the light text and makes contrast worse (FabledSword, 2026-08).
 *
 * theme.css carries the results for the shipped palette as literals, and a test
 * holds the two in step. A site's own brand colours (utils/brand.ts) are not
 * known until run time, so their `-fg` is computed here when they are applied.
 */

export type Rgb = readonly [number, number, number];
export type Mode = "dark" | "light";

/** The surfaces a chip can sit on, and the text ink, per theme. Copied from
 *  theme.css (obsidian, iron, slate; parchment): change one, change both — the
 *  test beside this file fails when the theme's own -fg values stop matching. */
export const SURFACES: Record<Mode, { surfaces: Rgb[]; ink: Rgb }> = {
  dark: { surfaces: [[13, 16, 22], [28, 33, 44], [40, 47, 61]], ink: [233, 237, 244] },
  light: { surfaces: [[230, 234, 243], [255, 255, 255], [222, 228, 239]], ink: [24, 32, 46] },
};

/** The tints in use, `/5` through `/25`, hover states included. */
const TINTS = [0.05, 0.1, 0.15, 0.2, 0.25];
/** A hair over AA's 4.5, so rounding to whole channels cannot drop below it. */
const FLOOR = 4.6;
const STEP = 0.05;

function luminance([r, g, b]: Rgb): number {
  const lin = (c: number) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

export function contrast(a: Rgb, b: Rgb): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

export function mix(from: Rgb, to: Rgb, t: number): Rgb {
  return from.map((c, i) => Math.round(c + (to[i] - c) * t)) as unknown as Rgb;
}

/** The lowest contrast `text` reaches on any tint of `hue` over any surface. */
export function worstOnTint(text: Rgb, hue: Rgb, mode: Mode): number {
  const { surfaces } = SURFACES[mode];
  let worst = Infinity;
  for (const s of surfaces) for (const a of TINTS) worst = Math.min(worst, contrast(text, mix(s, hue, a)));
  return worst;
}

/** `hue` moved toward the ink by the least that clears the floor on every tint.
 *  The least, because every step toward the ink is a step away from the hue. */
export function fgFor(hue: Rgb, mode: Mode): Rgb {
  const { ink } = SURFACES[mode];
  for (let i = 0; i <= 1 / STEP; i++) {
    const candidate = mix(hue, ink, i * STEP);
    if (worstOnTint(candidate, hue, mode) >= FLOOR) return candidate;
  }
  return ink;
}

/** "52 168 119" → [52, 168, 119]; the channel form theme.css's tokens use. */
export function parseChannels(channels: string): Rgb | null {
  const parts = channels.trim().split(/\s+/).map(Number);
  if (parts.length !== 3 || parts.some((n) => !Number.isInteger(n) || n < 0 || n > 255)) return null;
  return parts as unknown as Rgb;
}

export function toChannels(rgb: Rgb): string {
  return rgb.join(" ");
}
