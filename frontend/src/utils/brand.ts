import type { PublicConfig } from "../stores/config";
import { fgFor, parseChannels, toChannels } from "./contrast";

// "#4a6b5c" -> "74 107 92" — the space-separated RGB channels our --fs-* tokens
// use (so Tailwind's rgb(var(--fs-x) / <alpha>) opacity modifiers keep working).
export function hexToChannels(hex: string): string | null {
  const m = /^#?([0-9a-fA-F]{6})$/.exec(hex.trim());
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return `${(n >> 16) & 255} ${(n >> 8) & 255} ${n & 255}`;
}

function setToken(name: string, hex: string | null | undefined): void {
  const root = document.documentElement;
  const channels = hex ? hexToChannels(hex) : null;
  // An inline override on <html> beats theme.css's :root AND [data-theme] rules,
  // so one brand value applies to both light and dark. Removing it falls back to
  // the shipped default.
  if (channels) root.style.setProperty(name, channels);
  else root.style.removeProperty(name);
}

// A brand colour's legible-on-its-own-tint partner, per theme (utils/contrast.ts).
// theme.css picks the half for the current theme, which is why this writes both:
// the override itself is one value for both themes, its -fg is not.
function setFgTokens(name: string, hex: string | null | undefined): void {
  const root = document.documentElement;
  const rgb = hex ? parseChannels(hexToChannels(hex) ?? "") : null;
  for (const mode of ["dark", "light"] as const) {
    const prop = `${name}-fg-${mode}`;
    if (rgb) root.style.setProperty(prop, toChannels(fgFor(rgb, mode)));
    else root.style.removeProperty(prop);
  }
}

// Apply per-instance brand colors by overriding the --fs-* tokens. Null / absent
// / invalid → remove the override so the shipped theme default applies.
export function applyBrand(config: PublicConfig | null): void {
  setToken("--fs-accent", config?.brand_accent);
  setToken("--fs-secondary", config?.brand_secondary);
  // The page's light is lit in the brand's own colours too (theme.css --fs-glow).
  setToken("--fs-glow", config?.brand_accent);
  setToken("--fs-glow-2", config?.brand_secondary);
  setFgTokens("--fs-accent", config?.brand_accent);
  setFgTokens("--fs-secondary", config?.brand_secondary);
}
