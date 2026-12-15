import type { ReactNode } from 'react';
import type { EntityExtraction } from '../api/client';

// Boundary: location_alternatives is list[dict[str, Any]] on the backend; this is the shape it renders.
type LocationAlternative = { value?: string; lat?: number; lng?: number; confidence: number };

// Everything the extraction found, for a dispatcher who wants to check it.
export default function EntityPanel({
    extraction,
}: {
    extraction?: Partial<EntityExtraction> | null;
}) {
    if (!extraction) {
        return <p className="text-sm text-muted">No extraction details for this request.</p>;
    }
    const e = extraction;
    const missing = <span className="text-muted">not found</span>;
    const alternatives = (e.location_alternatives ?? []) as LocationAlternative[];

    const rows: [string, ReactNode][] = [
        // The confidences are secondary: the request panel's "How it was scored" has them.
        ['Need', e.need_type || missing],
        ['Quantity', e.quantity || missing],
        ['Location', e.location || missing],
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
        <div className="rounded-lg bg-elevated p-4 text-sm">
            <dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
                {rows.map(([name, value]) => (
                    <div key={name}>
                        <dt className="text-xs text-muted">{name}</dt>
                        <dd className="text-fg">{value}</dd>
                    </div>
                ))}
            </dl>
            {alternatives.length > 0 && (
                <div className="mt-3 border-t border-line pt-3">
                    <p className="text-xs text-warning">
                        The place was ambiguous. Other places it could be:
                    </p>
                    <ul className="mt-1 text-fg">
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
