import type { Availability } from '../api/client';
import { checkCoordinates, checkName } from './forms';

export const AVAILABILITY: Record<Availability, { label: string; chip: string }> = {
    available: { label: 'Available', chip: 'bg-success/10 text-success' },
    out_of_stock: { label: 'Out of stock', chip: 'bg-warning/10 text-warning' },
    archived: { label: 'Archived', chip: 'bg-elevated text-muted' },
};

export const capital = (s: string) => s[0].toUpperCase() + s.slice(1);

/** A request's need as a heading: "Medical", or "Need not identified". */
export const needLabel = (need: string | null | undefined) =>
    need ? capital(need) : 'Need not identified';

/** The fields shared by create and edit: place, coordinates, provider. */
export type Place = { provider: string; location: string; lat: string; lng: string };

export function checkPlace(p: Place): string | null {
    return placeProblem(p)?.message ?? null;
}

/** The first thing wrong in a form, and the field it belongs to (shown under that field). */
export type Problem = {
    field: 'provider' | 'location' | 'coords' | 'units' | 'reason' | 'name';
    message: string;
};

/** The first thing wrong with a place, by field, or null. */
export function placeProblem(p: Place): Problem | null {
    if (!p.provider) return { field: 'provider', message: 'Pick a provider.' };
    const name = checkName(p.location, 'place name');
    if (name) return { field: 'location', message: name };
    const coords = checkCoordinates(p.lat, p.lng);
    return coords ? { field: 'coords', message: coords } : null;
}
