// What the API checks, checked before sending so a form can say what's wrong at once. The API
// checks again and its message is shown when it refuses.

// Mirrors MAX_UNITS in backend/app/schemas/crisis.py.
export const MAX_UNITS = 1_000_000;
// Mirrors MAX_NAME_CHARS in backend/app/schemas/crisis.py (the columns are VARCHAR(255)).
export const MAX_NAME_CHARS = 255;
// Mirrors MAX_STATUS_REASON_CHARS in backend/app/schemas/crisis.py.
export const MAX_REASON_CHARS = 500;
// Mirrors MUMBAI_SERVICE_REGION in backend/app/utils/geo.py: Greater Mumbai, Thane, Navi Mumbai.
export const MUMBAI_REGION = { minLat: 18.85, maxLat: 19.35, minLng: 72.75, maxLng: 73.1 };

/** A whole number of units in [min, MAX_UNITS], or an error message. */
export function checkUnits(value: string, min: number): string | null {
    const n = Number(value);
    if (value.trim() === '' || !Number.isInteger(n)) return 'Enter a whole number.';
    if (n < min) return `Enter at least ${min}.`;
    if (n > MAX_UNITS) return `Enter at most ${MAX_UNITS.toLocaleString('en-IN')}.`;
    return null;
}

/** Both coordinates, inside the service region, or an error message. */
export function checkCoordinates(lat: string, lng: string): string | null {
    const a = Number(lat);
    const b = Number(lng);
    if (lat.trim() === '' || lng.trim() === '' || Number.isNaN(a) || Number.isNaN(b)) {
        return 'Enter both latitude and longitude.';
    }
    const r = MUMBAI_REGION;
    if (a < r.minLat || a > r.maxLat || b < r.minLng || b > r.maxLng) {
        return `That point is outside the Mumbai service region (latitude ${r.minLat} to ${r.maxLat}, longitude ${r.minLng} to ${r.maxLng}).`;
    }
    return null;
}

/** A trimmed, non-empty name of at most MAX_NAME_CHARS, or an error message. */
export function checkName(value: string, what: string): string | null {
    const name = value.trim();
    if (!name) return `Enter a ${what}.`;
    if (name.length > MAX_NAME_CHARS) return `Keep the ${what} under ${MAX_NAME_CHARS} characters.`;
    return null;
}

/** A required reason, or an error message. */
export function checkReason(value: string): string | null {
    if (!value.trim()) return 'Give a reason.';
    if (value.trim().length > MAX_REASON_CHARS) {
        return `Keep the reason under ${MAX_REASON_CHARS} characters.`;
    }
    return null;
}

/** The aria attributes of a field whose error, if any, is the element `id` (FieldError). */
export const invalid = (id: string, problem?: string | null) =>
    problem ? { 'aria-invalid': true, 'aria-describedby': id } : {};
