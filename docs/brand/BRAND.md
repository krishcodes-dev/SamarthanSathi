# SamarthanSathi brand kit

From Krish's identity system in Canva (December 2026). The mark was traced from the slide
exports into vector paths; the wordmark and tagline are set in Manrope and converted to outlines,
so every SVG renders the same without the font installed.

## Where the mark comes from

The S began as an image Krish generated with ChatGPT. He refined it in Canva into this identity
system (the mark, the lockups, the colours and the lines below), and it was then traced into
vector paths: the SVGs in `svg/` are those paths, not the original image.

## In this repo

- `docs/brand/`: this file, the SVG masters (`svg/`) and the loader (`loader/`). The kit's
  `preview.html`, PNGs, avatars and GitHub social preview stay outside the repo.
- `frontend/public/`: the favicons, `site.webmanifest` and `og-image.png`.
- `frontend/src/assets/brand/`: the marks the app shows (`mark-on-dark.svg`,
  `lockup-on-dark.svg`). The loader's two halves are ported into `BrandLoader.tsx`, with the
  keyframes in `index.css` (the CSP blocks an inline `<style>`).

## Name and lines

- **Name:** SamarthanSathi, one word, one colour in the logo.
- **Tagline (logo lockup):** Clarity in crisis
- **Landing-page subheading:** Connecting help. Coordinating hope.
- **Descriptor:** Crisis-request triage and dispatch for Mumbai · public demo

## Colour

| Name | Hex | Role |
|---|---|---|
| Midnight Navy | `#0B111B` | Canvas, and text on teal |
| Teal | `#54D6BE` | Brand colour, primary buttons (navy text), key highlights |
| White | `#F5F7FA` | Text and surfaces on navy |
| Electric Blue | `#407BFF` | Links and focus rings |
| Deep Teal | `#0E7C6B` | Teal for **text on light backgrounds** only |
| Muted | `#A3B0C2` | Secondary text on navy |

Contrast (WCAG 2.2; 4.5:1 needed for body text, 3:1 for large text and UI parts):

| Pair | Ratio | Use |
|---|---|---|
| White on Navy | 17.6:1 | Body text |
| Teal on Navy | 10.6:1 | Highlights, large and small text |
| Navy on Teal | 10.6:1 | Primary button labels |
| Muted on Navy | 8.6:1 | Secondary text |
| Electric Blue on Navy | 4.95:1 | Links (passes for body text) |
| White on Electric Blue | 3.56:1 | **Large text only.** No small white text on blue buttons |
| Teal on White | 1.67:1 | **Never for text.** Use Deep Teal (4.76:1) |

Teal is the brand, not a status. Urgency (U1–U5) and request statuses keep their own colours, so a
teal highlight never reads as "OK" or "resolved".

## Type

Manrope (SIL Open Font License 1.1, `fonts-OFL-Manrope.txt`). Bold for headlines, SemiBold for
section titles, Regular for body. On the web, bundle it with the site (`@fontsource-variable/manrope`): the
dashboard's Content-Security-Policy only allows fonts from the site itself.

## Logo use

- Clear space: at least the height of the mark's inner curve on every side.
- `mark-on-dark` / `lockup-on-dark` on navy or dark photos; `mark-on-light` / `lockup-on-light` on
  light surfaces; the mono versions for one-colour use.
- Smallest sizes: the mark alone at 16 px only inside its navy tile (`favicon`); the lockup no
  smaller than 120 px wide.
- Don't stretch, recolour, rotate or add effects; don't place it on busy, low-contrast images.

## Files

| Folder | What |
|---|---|
| `svg/` | Masters: `mark-on-dark`, `mark-on-light`, `mark-mono-white`, `mark-mono-navy`, `app-icon` (navy tile), `lockup-on-dark`, `lockup-on-light`, `readme-banner` |
| `favicon/` | `favicon.svg`, `favicon.ico` (16/32/48), `favicon-32.png`, `apple-touch-icon.png` (180), `icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `site.webmanifest`, `head-snippet.html` |
| `social/` | `og-image.png` (1200×630, link previews), `github-social-preview.png` (1280×640), `readme-banner.png` |
| `avatars/` | `telegram-avatar.png`, `whatsapp-profile.png` (640×640, safe for circular crops) |
| `loader/` | `brand-loader.svg`: the two halves drawing together in a 2.4 s loop; it stays still when the visitor asks for reduced motion |
| `png/` | Raster lockups and marks for documents and slides |

## Where each goes

- **Web app (Phase 9B):** `favicon/*` and `social/og-image.png` into `frontend/public/`, the SVG masters into the app's
  assets, `head-snippet.html` into `index.html`'s `<head>`. Use the loader on the server-waking
  screen, always with its text ("Waking the server…") beside it and never as a fake progress bar.
- **README:** `svg/readme-banner.svg` at the top.
- **GitHub:** Settings → General → Social preview → upload `social/github-social-preview.png`.
- **Telegram:** @BotFather → `/setuserpic` → choose the bot → send `avatars/telegram-avatar.png`.
- **WhatsApp:** Meta's WhatsApp Manager → the phone number → profile photo, if the test number
  allows it.
- **Video:** the lockup for the intro and outro cards.
