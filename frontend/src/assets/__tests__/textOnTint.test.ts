/**
 * Text on a tint of its own colour takes the colour's `-fg` partner.
 *
 * `bg-accent/15 text-accent` looks harmonious and measured 2.89:1 here, against
 * WCAG AA's 4.5 for text; the worst pairing, warning on its own tint in the light
 * theme, was 1.45. Nothing about the class list looks wrong, which is how
 * nineteen of them accumulated — so this is a test and not a comment.
 *
 * Two halves: theme.css's shipped `-fg` values are what utils/contrast.ts
 * computes (so the numbers are derived, not hand-tuned), and no element pairs a
 * hue as text with a tint of the same hue.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { SURFACES, contrast, fgFor, parseChannels, worstOnTint, type Mode, type Rgb } from "../../utils/contrast";

// Off disk, not through `?raw`: vitest swaps every .css module for an empty
// string, query and all (the trap noRemoteAssets.test.ts records), and an empty
// sheet would make the first half of this file vacuous. The path is a variable
// on purpose: Vite rewrites `new URL("<literal>", import.meta.url)` into a served
// asset URL, which fileURLToPath rejects.
const SHEET = "../theme.css";
const theme = readFileSync(fileURLToPath(new URL(SHEET, import.meta.url)), "utf8");

const HUES = ["accent", "secondary", "moss", "bronze", "warning", "error", "info"] as const;

/** `--name: r g b;` declarations inside one rule block of theme.css. */
function block(selector: string): Record<string, string> {
  const start = theme.indexOf(`${selector} {`);
  const body = theme.slice(start, theme.indexOf("\n}", start));
  const out: Record<string, string> = {};
  for (const m of body.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/(--fs-[\w-]+):\s*([^;]+);/g)) out[m[1]] = m[2].trim();
  return out;
}

const dark = block(":root");
const light = { ...dark, ...block('[data-theme="light"]') };
const sheets: Record<Mode, Record<string, string>> = { dark, light };

/** A token's channels in a theme, following one `var()` hop (the -fg-dark/-light pair). */
function channels(mode: Mode, name: string): Rgb {
  let v = sheets[mode][name];
  const ref = /^var\((--fs-[\w-]+)\)$/.exec(v ?? "");
  if (ref) v = sheets[mode][ref[1]];
  const rgb = parseChannels(v ?? "");
  if (!rgb) throw new Error(`${name} has no channels in ${mode}: ${v}`);
  return rgb;
}

describe("theme.css -fg tokens", () => {
  it("is reading the real sheet", () => {
    expect(theme).toContain("--fs-accent-fg-dark");
  });

  it("copies its surfaces and ink from the theme", () => {
    for (const mode of ["dark", "light"] as const) {
      expect(SURFACES[mode].surfaces).toEqual(
        ["--fs-obsidian", "--fs-iron", "--fs-slate"].map((n) => channels(mode, n)),
      );
      expect(SURFACES[mode].ink).toEqual(channels(mode, "--fs-parchment"));
    }
  });

  it("keeps tertiary text (timestamps, counts, labels) readable on every surface", () => {
    for (const mode of ["dark", "light"] as const) {
      const ash = channels(mode, "--fs-ash");
      for (const surface of SURFACES[mode].surfaces) {
        expect(contrast(ash, surface), `${mode} on ${surface.join(" ")}`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it("ships exactly what contrast.ts computes, and each clears AA on its tint", () => {
    for (const mode of ["dark", "light"] as const) {
      for (const hue of HUES) {
        const base = channels(mode, `--fs-${hue}`);
        const fg = channels(mode, `--fs-${hue}-fg`);
        expect([mode, hue, fg]).toEqual([mode, hue, fgFor(base, mode)]);
        expect(worstOnTint(fg, base, mode)).toBeGreaterThanOrEqual(4.5);
      }
    }
  });
});

// Every class-bearing string an element can carry. A template tag is taken
// whole, because its static `class` and its `:class` sit side by side and the
// pairing is across the two; a .ts helper's class strings are taken one by one.
const vue = import.meta.glob("../../**/*.vue", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const ts = import.meta.glob(["../../**/*.ts", "!../../**/__tests__/**"], { query: "?raw", import: "default", eager: true }) as Record<string, string>;

/** Hues painted as text on a tint of themselves, within one class-bearing chunk. */
function sameHuePairs(chunk: string): string[] {
  const words = chunk.split(/[\s"'`{}[\],:?]+/);
  const bare = (w: string) => w.slice(w.lastIndexOf(":") + 1);
  const texts = new Set(words.map(bare).filter((w) => /^text-[a-z]+$/.test(w)).map((w) => w.slice(5)));
  const tints = new Set(words.map(bare).map((w) => /^bg-([a-z]+)\/\d+$/.exec(w)?.[1]).filter(Boolean));
  return HUES.filter((h) => texts.has(h) && tints.has(h));
}

describe("text on a tint of its own colour", () => {
  it("is caught by the check (so a pass means something)", () => {
    expect(sameHuePairs(`class="rounded bg-accent/15 text-accent"`)).toEqual(["accent"]);
    expect(sameHuePairs(`:class="on ? 'bg-error/15 text-error' : ''"`)).toEqual(["error"]);
    expect(sameHuePairs(`class="text-error hover:bg-error/15"`)).toEqual(["error"]);
    expect(sameHuePairs(`class="bg-accent/15 text-accent-fg"`)).toEqual([]);
    expect(sameHuePairs(`class="bg-accent/15 text-secondary"`)).toEqual([]);
  });

  it("is never painted with the raw hue", () => {
    // Globbing nothing would pass vacuously.
    expect(Object.keys(vue).length).toBeGreaterThan(50);
    expect(Object.keys(ts).length).toBeGreaterThan(50);
    const found: string[] = [];
    for (const [path, src] of Object.entries(vue)) {
      for (const tag of src.matchAll(/<[A-Za-z][^<>]*?>/gs)) {
        for (const hue of sameHuePairs(tag[0])) found.push(`${path}: text-${hue} on bg-${hue}/… → text-${hue}-fg`);
      }
    }
    // Comments first: a comment explaining the rule quotes the very pairing it
    // forbids (contrast.ts does), and a guard that flags its own documentation
    // teaches people to stop writing it.
    for (const [path, raw] of Object.entries(ts)) {
      const src = raw.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");
      for (const str of src.matchAll(/"[^"\n]*"|'[^'\n]*'|`[^`]*`/g)) {
        for (const hue of sameHuePairs(str[0])) found.push(`${path}: text-${hue} on bg-${hue}/… → text-${hue}-fg`);
      }
    }
    expect(found).toEqual([]);
  });
});
