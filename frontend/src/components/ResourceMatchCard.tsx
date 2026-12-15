import { useState } from 'react';
import DispatchButton from './DispatchButton';
import { CheckCircle, MapPin, Package } from 'lucide-react';
import type { DispatchResult, ResourceMatch } from '../api/client';

// Availability is derived on the server (archived, out of stock or available); matches only
// carry available resources, but the card says what it got.
const AVAILABILITY_LABEL: Record<ResourceMatch['availability'], string> = {
    available: 'available',
    out_of_stock: 'out of stock',
    archived: 'archived',
};

export default function ResourceMatchCard({
    match,
    requestId,
    remainingQuantity,
    onDispatch,
    sample = false,
}: {
    match: ResourceMatch;
    requestId: string;
    remainingQuantity?: number | null;
    onDispatch?: (result: DispatchResult) => void;
    /** The landing page's labelled sample: no score (a ranking value, easily read as a
     * probability out of context) and no dispatch button. */
    sample?: boolean;
}) {
    const {
        provider_name,
        resource_type,
        quantity_available,
        availability,
        match_score,
        distance_km,
    } = match;
    const [dispatched, setDispatched] = useState(false);

    return (
        <div className="rounded-lg border border-line p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                    <h5 className="text-sm font-semibold text-fg">{provider_name}</h5>
                    <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-muted">
                        <span className="flex items-center gap-1 capitalize">
                            <Package size={12} aria-hidden="true" /> {resource_type}
                        </span>
                        <span className="flex items-center gap-1">
                            <MapPin size={12} aria-hidden="true" /> {distance_km.toFixed(1)} km
                        </span>
                        <span>
                            {quantity_available} units {AVAILABILITY_LABEL[availability]}
                        </span>
                    </div>
                </div>
                {!sample && (
                    <span className="chip bg-elevated text-fg">
                        {(match_score * 100).toFixed(0)}% match
                    </span>
                )}
            </div>

            {/* How the score was made: there when wanted, out of the way otherwise */}
            {match.reasoning && match.reasoning.length > 0 && (
                <details className="mt-2 text-xs text-muted">
                    <summary className="cursor-pointer py-3.5 font-medium text-muted">
                        Why this match
                    </summary>
                    <ul className="space-y-1 rounded-md bg-elevated p-2">
                        {match.reasoning.map((line, idx) => (
                            <li key={idx}>{line}</li>
                        ))}
                    </ul>
                </details>
            )}

            {!sample && (
                <div className="mt-3">
                    {dispatched ? (
                        <p className="flex items-center gap-2 text-sm font-medium text-success">
                            <CheckCircle size={16} aria-hidden="true" /> Dispatched
                        </p>
                    ) : (
                        <DispatchButton
                            requestId={requestId}
                            resourceId={match.resource_id}
                            suggestedQuantity={remainingQuantity ?? undefined}
                            maxQuantity={quantity_available}
                            onSuccess={(result) => {
                                setDispatched(true);
                                onDispatch?.(result);
                            }}
                        />
                    )}
                </div>
            )}
        </div>
    );
}
