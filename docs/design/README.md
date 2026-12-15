# Design

The redesign's spec (gameplan decision log, 2026-12-12) is the two files beside this one, kept as
they were written:

- [`samarthansathi-frontend-audit.md`](samarthansathi-frontend-audit.md): a UX audit of the
  frontend at `main` on 2026-12-12, with the invariants a redesign must keep.
- [`samarthansathi-design-kit.md`](samarthansathi-design-kit.md): tokens, the landing page, the
  dispatcher workspace, reporting, responsive behaviour and the accessibility contract.

Where they disagree with this page, **this page wins**. The brand itself (mark, colours, lines,
logo use) is in [`docs/brand/BRAND.md`](../brand/BRAND.md); the decision record is ADR 0037.

## Corrections to the spec

1. **Dark only.** Ignore the light theme. The page sets `color-scheme: dark`, so native controls
   (scrollbars, date pickers, select menus) are dark too.
2. **Manrope, self-hosted, not Inter.** `@fontsource-variable/manrope`, bundled with the site (the
   CSP allows fonts only from `'self'`). Tabular numbers (`tabular-nums`) for codes, counts and
   times. No serif accent word.
3. **Lines.** Headline "Clarity in crisis." (not "Every second matters."); subheading "Connecting
   help. Coordinating hope."; descriptor "Crisis-request triage and dispatch for Mumbai · public
   demo".
4. **Primary buttons are brand teal with navy text** (10.6:1), not white on blue: white on
   Electric Blue is 3.56:1, large text only (BRAND.md).
5. **The map is in scope** (Phase 9C), drawn from stored coordinates only. Nothing on it is
   invented.
6. **The held feedback form surviving refreshes is a rule, not a bug.** A card whose post-dispatch
   feedback form is open stays mounted (`useStore.hold`) through every SSE refetch. Phase 9B
   doesn't touch it.
7. **No AI, no invented numbers.** The rules engine is never called AI or "trained". The landing
   page shows no accuracy, impact, response-time or live-activity figures; the Limits section
   links to the measured results in [`docs/nlp.md`](../nlp.md) instead.

## Visual direction

The gameplan names a dark operator-console concept as the feel. What we take: an atmospheric dark
hero (deep navy, soft light, a faint square grid), a centred headline with one short paragraph and
pill buttons, a compact transparent nav, and the product shown in a rounded, thin-bordered frame
rising out of the hero. Everything else is ours: our palette, Manrope only, our layout, and no
photograph (we own none): the atmosphere is CSS gradients, a grid and the brand glow.

## Tokens

Defined once as CSS variables in `frontend/src/index.css` (`--c-<name>: R G B`) and mapped in
`frontend/tailwind.config.js` as `rgb(var(--c-<name>) / <alpha-value>)`, so opacity modifiers
(`bg-u1/15`) work. The Tailwind config **replaces** the default palette: `bg-white` or
`text-gray-600` don't exist, and `src/test/palette.test.ts` fails if one is written anyway.

Ratios are WCAG 2.2 contrast against canvas / surface / elevated; `src/test/contrast.test.ts`
recomputes every text and background pair the app uses, tinted chips included (composited over
their surface).

| Token | Hex | Use | Canvas | Surface | Elevated |
|---|---|---|---|---|---|
| `canvas` | `#0B111B` | Page background; text on brand | | | |
| `surface` | `#141F2E` | Cards, panels, the nav | | | |
| `elevated` | `#1B293B` | Dialogs, menus, inputs, tinted rows | | | |
| `fg` | `#F5F7FA` | Text | 17.6 | 15.5 | 13.7 |
| `muted` | `#A3B0C2` | Secondary text | 8.6 | 7.6 | 6.7 |
| `line` | `#34445A` | Dividers and card edges (decorative) | 1.9 | 1.7 | 1.5 |
| `control` | `#6B7C93` | Input, select and checkbox borders (3:1 for UI parts) | 4.4 | 3.9 | 3.5 |
| `brand` | `#54D6BE` | Primary buttons (navy text, 10.6:1), highlights. **Never a status** | 10.6 | 9.3 | 8.2 |
| `ring` | `#407BFF` | Focus ring (3 px, 2 px offset) and non-text accents only | 4.95 | 4.34 | 3.85 |
| `link` | `#6E9BFF` | Link text (Electric Blue fails as body text on surface and elevated) | 7.0 | 6.2 | 5.5 |
| `u1` | `#FF777D` | U1 Critical | 7.4 | 6.5 | 5.7 |
| `u2` | `#FFAE70` | U2 High | 10.4 | 9.1 | 8.1 |
| `u3` | `#F4D477` | U3 Medium | 13.1 | 11.5 | 10.2 |
| `u4` | `#83B8FF` | U4 Low | 9.3 | 8.1 | 7.2 |
| `u5` | `#A3B0C2` | U5 Minimal | 8.6 | 7.6 | 6.7 |
| `success` | `#86D97A` | Success: a leaf green, well away from the teal brand | 11.0 | 9.7 | 8.6 |
| `warning` | `#F2B861` | Warnings and demo notices | 10.6 | 9.3 | 8.3 |
| `danger` | `#FF8A8A` | Errors, destructive actions | 8.3 | 7.3 | 6.5 |
| `info` | `#8DB8FF` | Informational notices | 9.4 | 8.3 | 7.3 |

**Chips and notices** put a low-alpha tint of a hue behind text of the same hue (`bg-u1/10
text-u1`, a 30 % border). An urgency chip always shows the U-number, the exact label from
`utils/urgency.ts` (U3 is "Medium") and the icon, never colour alone.

**Type** (Manrope): 12 / 14 / 16 / 20 / 24 / 32 / 48 / 72 px, and only those: the Tailwind
config replaces the font sizes with `text-xs`, `-sm`, `-base`, `-lg`, `-2xl`, `-3xl`, `-5xl` and
`-7xl` (`lg` is 20, `3xl` is 32; `xl`, `4xl` and `6xl` don't exist). Bold for headlines, SemiBold
for section titles, Regular for body. Inputs are 16 px on mobile, so iOS doesn't zoom.

**Spacing:** 4 / 8 / 12 / 16 / 24 / 32 / 48 / 64 / 96 px (Tailwind steps 1, 2, 3, 4, 6, 8, 12,
16, 24).

**Radius:** 8 px controls (`rounded-lg`), 12 px panels (`rounded-xl`), 24 px marketing
(`rounded-3xl`); marketing buttons may be pills (`rounded-full`).

**Focus:** a 3 px `ring` outline with a 2 px offset on every focusable element (an outline, not
a box-shadow, so the gap shows the surface beneath on any background).

**Motion:** 250–500 ms, fades and 12 px moves. `prefers-reduced-motion: reduce` stops all of it,
the hero's drift and the loader included.

## The shared classes

`frontend/src/index.css` keeps the class names the app already used, restyled on the tokens:
`.btn-primary` (teal, navy text), `.btn-secondary` (bordered), `.btn-ghost`, `.btn-danger`,
`.card`, `.chip`, `.field` (control border, 16 px on mobile), `.label`, `.notice` and its tones
(`.notice-info`, `.notice-warning`, `.notice-danger`, `.notice-success`), and `.link`.

## No `data:` assets

The CSP allows images and fonts only from `'self'`. Vite inlines small assets as `data:` URLs by
default, which the CSP would block, so `build.assetsInlineLimit` is 0 and
`frontend/scripts/check-no-data-urls.mjs` fails the build if the CSS or JS holds one.
