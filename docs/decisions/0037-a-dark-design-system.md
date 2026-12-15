# 0037. A dark design system, one dialog and one app shell

- **Status:** Accepted
- **Date:** 2026-12-15
- **Gameplan ref:** Phase 9, 9.6 (session 9B)

## Context

The prototype's screens were light Tailwind defaults: about 435 raw palette classes (`bg-blue-600`,
`text-gray-500` …) in 45 files, three hand-rolled modals with different keyboard behaviour, a
header per screen, and no brand. The brand kit (docs/brand/) and the redesign spec
(docs/design/) ask for a dark product with one identity. The site's CSP allows only `'self'` for
fonts, images and styles, and Vite inlines small assets as `data:` URLs by default.

## Decision

- **Dark only.** `color-scheme: dark`; one set of tokens as CSS variables (`"R G B"` triples in
  `src/index.css`), mapped in `tailwind.config.js` as `rgb(var(--c-x) / <alpha-value>)`. Tailwind's
  own palette is removed from the theme, so a raw palette class doesn't build; a test
  (`src/test/palette.test.ts`) fails on any left in `src/`, and another
  (`src/test/contrast.test.ts`) computes the WCAG ratio of every text and background pair the
  code uses, tinted chips composited over each surface. Brand teal is never a status colour.
- **Manrope, self-hosted** through `@fontsource-variable/manrope`: no font CDN, no CSP change.
  Tabular numbers for codes, counts and times.
- **One dialog** on the native `<dialog>` with `showModal()` (`components/Dialog.tsx`): the
  browser gives the top layer, the backdrop and `:modal`. What it doesn't give reliably is added in
  about 60 lines: Tab wraps inside, the rest of the page is `inert`, Escape is ignored while a
  request is in flight, focus returns to the opener. Full screen below 768 px. No backdrop-click
  close: a stray tap mustn't throw away a reporter's corrections.
- **One app shell** (`components/AppShell.tsx`) for the signed-in screens: a 220 px rail from
  1280 px, a compact top bar from 768 px, and below that a top bar with a bottom nav. Links are
  only those the role may open. A skip link and landmarks on every screen. Public pages share a
  small frame (`components/PublicLayout.tsx`).
- **No `data:` assets.** `build.assetsInlineLimit: 0`, and `npm run build` ends with
  `scripts/check-no-data-urls.mjs`, which fails the build if any built CSS or JS holds one.

## Consequences

- A new colour means a new token and a contrast check, not a class; the tests say which pair fails.
- No light theme. Adding one is a second set of variables, not a rewrite.
- The dialog relies on `inert` and `showModal`, in every current browser; jsdom lacks
  `showModal`, so the component falls back to the `open` attribute there.
- Every asset is a file the CSP already allows.

## Alternatives considered

- **A dialog library (Radix, Headless UI, react-aria):** proven, but a dependency and its own
  styling model for one component the platform now provides.
- **Tailwind's palette kept, with dark: variants:** twice the classes, and nothing stops a raw
  `text-gray-500` from coming back.
- **Google Fonts:** a third-party request and a CSP change, for a font that self-hosts in one
  package.
- **Keep the per-screen headers:** three navigation patterns to keep role-aware, instead of one.
