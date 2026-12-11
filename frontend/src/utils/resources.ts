import type { Availability } from '../api/client';
import { checkCoordinates, checkName } from './forms';

export const AVAILABILITY: Record<Availability, { label: string; chip: string }> = {
    available: { label: 'Available', chip: 'bg-green-50 text-green-800' },
    out_of_stock: { label: 'Out of stock', chip: 'bg-amber-50 text-amber-800' },
    archived: { label: 'Archived', chip: 'bg-gray-100 text-gray-700' },
};

export const capital = (s: string) => s[0].toUpperCase() + s.slice(1);

/** The fields shared by create and edit: place, coordinates, provider. */
export type Place = { provider: string; location: string; lat: string; lng: string };

export function checkPlace(p: Place): string | null {
    if (!p.provider) return 'Pick a provider.';
    return checkName(p.location, 'place name') ?? checkCoordinates(p.lat, p.lng);
}
