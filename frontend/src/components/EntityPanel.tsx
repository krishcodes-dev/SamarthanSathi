import type { ReactNode } from 'react';
import type { EntityExtraction } from '../api/client';

// Boundary: location_alternatives is list[dict[str, Any]] on the backend; this is the shape it renders.
type LocationAlternative = { value?: string; lat?: number; lng?: number; confidence: number };

const percent = (value?: number | null) =>
    value != null ? ` (${(value * 100).toFixed(0)}% confident)` : '';

// Everything the extraction found, for a dispatcher who wants to check it.
export default function EntityPanel({
    extraction,
}: {
    extraction?: Partial<EntityExtraction> | null;
}) {
    if (!extraction) {
        return <p className="text-sm text-gray-600">No extraction details for this request.</p>;
    }
    const e = extraction;
    const missing = <span className="text-gray-500">not found</span>;
    const alternatives = (e.location_alternatives ?? []) as LocationAlternative[];

    const rows: [string, ReactNode][] = [
        ['Need', e.need_type ? `${e.need_type}${percent(e.need_type_confidence)}` : missing],
        ['Quantity', e.quantity ? `${e.quantity}${percent(e.quantity_confidence)}` : missing],
        ['Location', e.location ? `${e.location}${percent(e.location_confidence)}` : missing],
        [
            'Coordinates',
            e.latitude && e.longitude
                ? `${e.latitude.toFixed(4)}°N, ${e.longitude.toFixed(4)}°E`
                : missing,
        ],
        ['Contact', e.contact || missing],
        ['People affected', e.affected_count || missing],
    ];

    return (
        <div className="rounded-lg bg-gray-50 p-4 text-sm">
            <dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
                {rows.map(([name, value]) => (
                    <div key={name}>
                        <dt className="text-xs text-gray-600">{name}</dt>
                        <dd className="text-gray-900">{value}</dd>
                    </div>
                ))}
            </dl>
            {alternatives.length > 0 && (
                <div className="mt-3 border-t border-gray-200 pt-3">
                    <p className="text-xs text-amber-800">
                        The place was ambiguous. Other places it could be:
                    </p>
                    <ul className="mt-1 text-gray-800">
                        {alternatives.map((alt, idx) => (
                            <li key={idx}>
                                {alt.value} ({(alt.confidence * 100).toFixed(0)}%)
                            </li>
                        ))}
                    </ul>
                </div>
            )}
        </div>
    );
}
