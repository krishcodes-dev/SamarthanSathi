import { useEffect, useRef, useState } from 'react';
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
    onConflict,
    requestLabel,
    rank,
    sample = false,
}: {
    match: ResourceMatch;
    requestId: string;
    remainingQuantity?: number | null;
    onDispatch?: (result: DispatchResult) => void;
    /** A dispatch was refused with a 409: refetch the stock and the need */
    onConflict?: () => void;
    /** How the dispatch confirmation names the request */
    requestLabel?: string;
    /** Its place in the ranking (1 is the best), as on the map's numbered pins */
    rank?: number;
    /** The landing page's labelled sample: no dispatch button. */
    sample?: boolean;
}) {
    // The ranking score and its weights are under the request panel's one "How it was scored"
    // disclosure: a ranking value, easily read as a probability out of context.
    const { provider_name, resource_type, quantity_available, availability, distance_km } = match;
    // 'sent' moves focus to the confirmation; 'met' leaves it to the panel's "Need met" notice.
    const [dispatched, setDispatched] = useState<false | 'sent' | 'met'>(false);
    const confirmation = useRef<HTMLParagraphElement>(null);
    useEffect(() => {
        if (dispatched === 'sent') confirmation.current?.focus();
    }, [dispatched]);

    return (
        <div className="rounded-lg border border-line p-4">
            <div className="flex items-start gap-3">
                {rank != null && (
                    <span
                        className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-fg text-sm font-bold tabular-nums text-fg"
                        aria-hidden="true"
                    >
                        {rank}
                    </span>
                )}
                <div>
                    <p className="text-sm font-semibold text-fg">
                        {rank != null && <span className="sr-only">Rank {rank}: </span>}
                        {provider_name}
                    </p>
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
            </div>

            {!sample && (
                <div className="mt-3">
                    {dispatched ? (
                        <p
                            ref={confirmation}
                            tabIndex={-1}
                            className="flex items-center gap-2 text-sm font-medium text-success"
                        >
                            <CheckCircle size={16} aria-hidden="true" /> Dispatched
                        </p>
                    ) : (
                        <DispatchButton
                            requestId={requestId}
                            resourceId={match.resource_id}
                            suggestedQuantity={remainingQuantity ?? undefined}
                            maxQuantity={quantity_available}
                            requestLabel={requestLabel}
                            resourceName={provider_name}
                            onConflict={onConflict}
                            onSuccess={(result) => {
                                setDispatched(
                                    result.request_status === 'fulfilled' ? 'met' : 'sent',
                                );
                                onDispatch?.(result);
                            }}
                        />
                    )}
                </div>
            )}
        </div>
    );
}
