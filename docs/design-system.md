# Design notes

How Roundtable looks, and the few rules that keep it consistent. The values live in
[`frontend/src/assets/theme.css`](../frontend/src/assets/theme.css) as `--fs-*` custom properties; the
Android app carries the same values in its theme.

## Look

Modern and restrained, with a hint of manuscript and heraldry in the palette and type, never fantasy
imagery. Dark first; the light theme is a warm parchment that matches it rather than an inversion.

## Colour

| Token | Used for |
|---|---|
| `--fs-obsidian`, `--fs-iron`, `--fs-slate` | Page, card and hovered surfaces |
| `--fs-parchment`, `--fs-vellum`, `--fs-ash` | Text, from primary to muted |
| `--fs-pewter` | Hairline borders |
| `--fs-moss`, `--fs-bronze`, `--fs-oxblood` | Primary, secondary and destructive buttons |
| `--fs-info`, `--fs-warning`, `--fs-error` | Status, each with an `-fg` colour for text on it |
| `--fs-accent` | The community's accent (below) |
| `--fs-secondary` | The community's second brand colour |

**The accent** marks identity and "you are here": the wordmark, the active room, tab and nav item, the
compose cursor and selection, and tag pills. It is never on action buttons, body text or general
chrome, so a Save button looks the same everywhere. The default accent is green (`#34A877`); on the
light theme it deepens (`#15803D`) because the base value does not reach WCAG AA on parchment.

**Each community can set its own accent and secondary colour** in Admin → Settings → Branding. The app
derives the readable text colour for each (`--fs-accent-fg`, `--fs-secondary-fg`) and warns when a choice
falls below AA on either theme.

**Contrast:** all text meets WCAG AA on the surface it sits on. Icons and other non-text marks meet 3:1.

## Type

- **Space Grotesk** for display text, at 18px and above only.
- **Inter** for everything else.
- **JetBrains Mono** for code.

Sentence case everywhere. Two weights only, 400 and 500. All caps only for the smallest labels. All three
fonts ship with the app (see their licences in `frontend/src/assets/fonts`); nothing is fetched from a font
service.

## Shape and spacing

Radii from `--fs-radius-sm` to `--fs-radius-xl`. Borders are structural hairlines in `--fs-pewter` that
say where one thing ends, not decoration. Long text is held to `--fs-measure`.

## Icons

[Lucide](https://lucide.dev), outline by default, filled only for an active or selected state, on 16px
and 24px grids.

## Words

Plain words for anything you act on: Save, Cancel, Leave space. A little character only where someone
is waiting or something went wrong: loading, empty states, errors. Be brief.
