import { lazy } from 'react';

// The service region, [min_lat, max_lat, min_lng, max_lng]: a copy of MUMBAI_SERVICE_REGION in
// backend/app/utils/geo.py (ADR 0026). The map can't be panned out of it. Change both together.
export const SERVICE_REGION = [18.85, 19.35, 72.75, 73.1] as const;
// Where the map starts when there is nothing to fit: central Mumbai, at a zoom that shows the city.
export const MUMBAI_CENTER: [number, number] = [19.076, 72.8777];
export const MUMBAI_ZOOM = 11;

// Stadia Maps' Alidade Smooth Dark raster tiles (ADR 0038). No key: domain authentication on the
// live site, nothing on localhost. {r} is "@2x" on a high-density screen.
export const TILE_URL = 'https://tiles.stadiamaps.com/tiles/alidade_smooth_dark/{z}/{x}/{y}{r}.png';
// Stadia's required attribution, exactly as its Alidade Smooth Dark Leaflet example gives it
// (https://docs.stadiamaps.com/map-styles/alidade-smooth-dark/). Leaflet shows it, always.
export const TILE_ATTRIBUTION =
    '&copy; <a href="https://stadiamaps.com/attribution/" target="_blank">Stadia Maps</a> ' +
    '&copy; <a href="https://openmaptiles.org/" target="_blank">OpenMapTiles</a> ' +
    '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>';

/**
 * One pin. `label` is what the pin shows (a U-number, a rank); `name` is its accessible name and
 * tooltip. Both are set as text (textContent, aria-label, title), never as HTML: they can hold a
 * reporter's words.
 */
export type Pin = {
    id: string;
    kind: 'request' | 'resource';
    lat: number;
    lng: number;
    label: string;
    name: string;
    /** The urgency token for a request pin's border (u1 … u5) */
    tone?: string;
};

/** A request's stored coordinates, or null: a pin is never placed at a guess. */
export function storedPlace(
    extraction:
        | {
              latitude?: number | null;
              longitude?: number | null;
          }
        | null
        | undefined,
): [number, number] | null {
    const lat = extraction?.latitude;
    const lng = extraction?.longitude;
    return typeof lat === 'number' && typeof lng === 'number' ? [lat, lng] : null;
}

// Leaflet loads only with a map: its own chunk, so the public pages' bundle doesn't grow.
export const LeafletMap = lazy(() => import('../components/LeafletMap'));
