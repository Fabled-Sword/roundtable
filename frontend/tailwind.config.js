// Colors are defined as CSS custom properties (RGB channels) in
// src/assets/theme.css so they can swap per theme via [data-theme]. The
// rgb(var(--fs-x) / <alpha-value>) form keeps Tailwind opacity modifiers
// (e.g. bg-accent/20) working.
const token = (name) => `rgb(var(--fs-${name}) / <alpha-value>)`;

export default {
  content: ["./index.html", "./src/**/*.{vue,ts}"],
  theme: {
    extend: {
      colors: {
        obsidian: token("obsidian"),
        iron: token("iron"),
        slate: token("slate"),
        pewter: token("pewter"),
        parchment: token("parchment"),
        vellum: token("vellum"),
        ash: token("ash"),
        moss: token("moss"),
        bronze: token("bronze"),
        oxblood: token("oxblood"),
        warning: token("warning"),
        error: token("error"),
        info: token("info"),
        accent: token("accent"),
        // Vivid teal — a foreground accent for "content energy" (trending, hot,
        // tags). Not a button fill (too bright for legible text on it).
        secondary: token("secondary"),
        // Text on a tint of its own colour (`bg-accent/15 text-accent-fg`): the
        // raw hue there fails AA. See theme.css and utils/contrast.ts.
        "accent-fg": token("accent-fg"),
        "secondary-fg": token("secondary-fg"),
        "moss-fg": token("moss-fg"),
        "bronze-fg": token("bronze-fg"),
        "warning-fg": token("warning-fg"),
        "error-fg": token("error-fg"),
        "info-fg": token("info-fg"),
        // Light text on solid colored fills (stays light in both themes).
        oncolor: token("oncolor"),
        // Overlay dim (stays dark in both themes).
        scrim: token("scrim"),
      },
      fontFamily: {
        display: ["Space Grotesk", "Inter", "sans-serif"],
        body: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      borderRadius: {
        sm: "4px",
        md: "8px",
        lg: "12px",
        xl: "16px",
      },
    },
  },
};
