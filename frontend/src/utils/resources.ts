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
    if (!p.provider) return 'Pick a provider.';
    return checkName(p.location, 'place name') ?? checkCoordinates(p.lat, p.lng);
}
