# 0038. Map tiles from Stadia Maps, and a Leaflet map that never takes HTML

- **Status:** Accepted
- **Date:** 2026-12-15
- **Gameplan ref:** Phase 9, 9.7 (session 9C)

## Context

The dispatcher workspace (Phase 9C) shows where requests and resources are: the queue as a map,
and in a request's pane a small map of the request and its top three matches. The app is dark
only (ADR 0037), so it needs dark raster tiles. It is a public demonstration with no budget, and
the dashboard's CSP allows images only from `'self'`, with `Referrer-Policy: no-referrer` on every
page (`frontend/vercel.json`).

The pins carry a reporter's words (the place they wrote), so they are untrusted text going into the map.

## Decision

**Tiles.** Stadia Maps' Alidade Smooth Dark raster tiles,
`https://tiles.stadiamaps.com/tiles/alidade_smooth_dark/{z}/{x}/{y}{r}.png`
(https://docs.stadiamaps.com/map-styles/alidade-smooth-dark/).

- **Plan.** The free plan: 200,000 credits a month, and no commercial use
  (https://stadiamaps.com/pricing/). Its terms allow "Demonstration purposes (products and pages
  which are exclusively for demonstration purposes)" (https://stadiamaps.com/terms-of-service/),
  which is what this demo is.
- **Authentication.** By domain, not by key, so there is no key in the code or the bundle
  (https://docs.stadiamaps.com/authentication/). The owner registers
  `samarthansathi.krishcodes.dev` in Stadia's client dashboard; localhost and 127.0.0.1 need
  nothing.
- **Referrer.** Domain authentication reads the Origin and Referer headers. The pages keep
  `Referrer-Policy: no-referrer`; only the tile layer sets `referrerPolicy: 'strict-origin'`.
  So a tile request carries the origin (`https://samarthansathi.krishcodes.dev/`) and never a path
  such as `/requests/<id>`. This was checked in a browser: the Referer was the origin only.
- **Attribution.** Always visible, in Leaflet's attribution control, with Stadia's exact text and
  links: © Stadia Maps (https://stadiamaps.com/attribution/), © OpenMapTiles
  (https://openmaptiles.org/), © OpenStreetMap (https://www.openstreetmap.org/copyright). These
  come from the style page's Leaflet example and https://docs.stadiamaps.com/attribution/.
  `TILE_ATTRIBUTION` in `src/utils/map.ts` is the only HTML string Leaflet receives, and it is a
  constant.
- **CSP.** `img-src 'self' https://tiles.stadiamaps.com`, and nothing else changes.
  `test_the_dashboard_headers_stay_strict` asserts exactly that directive and the no-referrer
  policy.
- **If tiles fail** (quota, authentication, offline): the tile layer is hidden, the pins stay on
  the canvas colour, and "Map tiles unavailable" shows. Nothing else changes.

**Leaflet, directly.** Leaflet 1.9.x with a small React wrapper (`components/LeafletMap.tsx`) and
no react-leaflet. The two maps need one component: pins, lines and a tile layer.

- **Lazy chunk.** It is loaded with `React.lazy` (`LeafletMap` in `src/utils/map.ts`), so Leaflet
  and its CSS are a separate chunk (152 kB, 44 kB gzipped; CSS 12 kB) that only the map views
  fetch. The main bundle is unchanged.
- **Leaflet's empty image.** Leaflet cancels an unneeded tile by setting its `src` to a `data:`
  GIF, which the CSP blocks (a console error on every pan). A small Vite plugin
  (`vite.config.js`) points it at the same GIF served from `public/leaflet-empty.gif`. The build
  fails if Leaflet stops holding that string, and `check-no-data-urls.mjs` still passes unchanged.

**No HTML from data.** Request text never goes to `divIcon({ html: string })`, `bindPopup` or
`bindTooltip` as a string, because Leaflet sets those with innerHTML.

- A pin is an element built with `textContent` and `setAttribute` (`pinElement`), and divIcon
  accepts an HTMLElement.
- The marker's title is set by Leaflet as an attribute.
- The selected request's card is React, drawn over the map, not a Leaflet popup.
- A test puts `<img src=x onerror=alert(1)>` in a location and checks that it shows as text, that
  no `img[src=x]` exists, and that `alert` is never called.

**Other rules.**
- Pins come only from stored coordinates. A request without them is listed under "No place on the
  map (N)".
- Every pin is focusable (Leaflet's `keyboard`), and Enter or Space selects it, because Leaflet's
  own Enter only opens popups and there are none.
- Everything on a map is also in a list.
- A map fits its pins once, or else shows Mumbai. It never flies anywhere, and animation is off
  when the visitor prefers reduced motion.
- `maxBounds` is the backend's `MUMBAI_SERVICE_REGION`, copied with a comment pointing at
  `backend/app/utils/geo.py`.
- On the small map, one finger scrolls the page and two move the map (dragging is off on touch,
  touch zoom on), and the wheel scrolls the page.

## Consequences

- Stadia sees each viewer's IP address and our origin (docs/privacy.md). Its free plan is
  non-commercial, so a commercial deployment would need a paid plan or another provider.
- If Stadia's quota runs out or the domain isn't registered, the maps degrade to pins only.
- The empty-image plugin depends on Leaflet's internals. It fails the build loudly instead of
  silently, so a Leaflet upgrade has to revisit it.
- There is a second copy of the service region (`SERVICE_REGION`); changing one means changing both.

## Alternatives considered

- **CARTO's dark basemap:** it now needs an API key in the tile URL (https://carto.com/basemaps).
  In a static single-page app that key would be public in the bundle.
- **OpenStreetMap's own tiles:** the standard style is light only, and the tile usage policy
  (https://operations.osmfoundation.org/policies/tiles/) warns that "heavy or inappropriate use"
  may be blocked "without notice". That is not a base to build a product's map on.
- **react-leaflet:** it adds a dependency and a context layer for two small maps. Its popup
  components would also invite rendering into Leaflet's HTML popups.
- **Vector tiles (MapLibre GL):** much heavier (WebGL, a larger chunk) and needs `worker-src` in
  the CSP, for nothing raster tiles don't already give.
- **Allowing `data:` in `img-src`:** this loosens the CSP for one library detail. The same-origin GIF
  costs one 26-byte file.
