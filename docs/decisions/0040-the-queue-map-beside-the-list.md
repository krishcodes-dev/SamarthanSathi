# 0040. The queue map beside the list, and how its pins stack

- **Status:** Accepted
- **Date:** 2026-12-16
- **Gameplan ref:** Phase 9D, Part B

## Context

Before 9D the Map view replaced the queue: at 1280 px and up the list disappeared, the map took the
left column and the request pane stayed on the right. Request pins and the 33 resource pins were
one size in Leaflet's marker pane, so resources could cover a U1. Two requests at one landmark
(Dadar Station, say) drew one pin on top of the other. The map fitted every pin on each refresh, so
a dispatcher's zoom was lost whenever the queue reloaded.

## Decision

- **Beside, from 1280 px.** Map view keeps the list on the left and puts the map in the right
  pane. Choosing a row or a pin opens a small card on the map; "Open details" swaps the pane to the
  request, and "Back to the map" swaps it back. Below 1280 px the map view is as before.
- **Requests above resources, by pane, not zIndexOffset.** Request pins live in their own Leaflet
  pane (`requests`, z-index 650, above `markerPane`'s 600). Leaflet sets each marker's z-index from
  its screen y plus `zIndexOffset`, so an offset only wins within the range it is given; a
  resource lower on the screen could still sit on top (seen in a test: 1296 against 4485). A pane
  is one stacking context above the other whatever the positions. Request pins are 36 px with
  their U label; resource pins are 22 px, filled with the control colour, with a box glyph built
  with `createElementNS` (never HTML, ADR 0038).
- **Merged, not clustered.** Requests at the same coordinates (to 5 decimals) become one pin with
  their count; selecting it lists them in the card. No clustering library: the queue is tens of
  requests, and a cluster that splits on zoom hides exactly the U1 a dispatcher looks for.
- **Fit once.** The map fits the request pins (with padding clear of the zoom control), else the
  resources, else Mumbai, on first draw only. "Fit to pins" refits on demand; a refresh never does.
  Resource pins redraw in place when a `resource_changed` event arrives.
- **"Show resources"** is a checkbox, on by default, kept in the URL (`resources=hide`).
- **Tiles heal.** After three tile errors without a success the map says "Map tiles unavailable";
  the next tile that loads clears it.

## Consequences

- One more pane to know about in `LeafletMap.tsx`; tests find request pins by it.
- Merging by rounded coordinates groups requests geocoded to the same landmark, which is what the
  gazetteer produces; two places a few metres apart stay two pins.

## Alternatives considered

- **zIndexOffset on request markers:** tried first; loses to screen-y stacking (above).
- **Leaflet.markercluster:** a dependency for a problem of tens of pins, and it hides urgency in
  cluster counts.
