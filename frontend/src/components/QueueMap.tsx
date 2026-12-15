import { Suspense, useEffect, useMemo, useState } from 'react';
import { MapPin } from 'lucide-react';
import api, { type QueueItem, type Resource } from '../api/client';
import { LeafletMap, storedPlace, type Pin } from '../utils/map';
import { needLabel } from '../utils/resources';
import { levelCode, urgencyStyle } from '../utils/urgency';
import QueueList from './QueueList';
import UrgencyBadge from './UrgencyBadge';

/**
 * The queue on a map: each request with stored coordinates, its pin showing the U-number, and the
 * resources (from the resources API) as squares. Selecting a pin selects the request, as its row
 * does, and a small card offers "Open details". A request without coordinates is listed under the
 * map, never placed at a guess; everything on the map is also in the lists below it.
 */
export default function QueueMap({
    rows,
    selectedId,
    heldIds,
    onSelect,
    onOpen,
}: {
    rows: QueueItem[];
    selectedId: string | null;
    heldIds: string[];
    onSelect: (id: string) => void;
    onOpen: (id: string) => void;
}) {
    const [resources, setResources] = useState<Resource[]>([]);
    const [resourceError, setResourceError] = useState<string | null>(null);
    useEffect(() => {
        api.listResources().then(setResources, (e: Error) => setResourceError(e.message));
    }, []);

    const placed = rows.filter((r) => storedPlace(r.extraction));
    const unplaced = rows.filter((r) => !storedPlace(r.extraction));
    const pins = useMemo<Pin[]>(
        () => [
            ...rows.flatMap((r) => {
                const at = storedPlace(r.extraction);
                if (!at) return [];
                const code = levelCode(r.urgency_level);
                const place = r.extraction?.location || 'place not identified';
                return [
                    {
                        id: r.id,
                        kind: 'request' as const,
                        lat: at[0],
                        lng: at[1],
                        label: code ?? 'U?',
                        name: `${urgencyStyle(r.urgency_level).label}: ${needLabel(r.need_type)}, ${place}`,
                        tone: code?.toLowerCase(),
                    },
                ];
            }),
            ...resources.map((res) => ({
                id: `resource-${res.id}`,
                kind: 'resource' as const,
                lat: res.latitude,
                lng: res.longitude,
                label: '',
                name: `Resource: ${res.provider_name}, ${res.resource_type}, ${res.quantity_available} units`,
            })),
        ],
        [rows, resources],
    );
    const selected = placed.find((r) => r.id === selectedId);

    return (
        <div className="space-y-3">
            <div role="region" aria-label="Map of the queue" className="relative">
                <Suspense
                    fallback={
                        <p className="flex h-[60vh] items-center justify-center rounded-lg border border-line text-sm text-muted">
                            Loading the map…
                        </p>
                    }
                >
                    <LeafletMap
                        pins={pins}
                        selectedId={selectedId}
                        onSelect={(pin) => pin.kind === 'request' && onSelect(pin.id)}
                        className="h-[60vh] min-h-80"
                    />
                </Suspense>
                {selected && (
                    // A React card over the map, not a Leaflet popup: its text is never HTML.
                    <div className="absolute bottom-8 left-2 right-2 z-[1000] rounded-lg border border-line bg-elevated p-3 shadow-lg sm:right-auto sm:max-w-xs">
                        <div className="flex flex-wrap items-center gap-2">
                            <UrgencyBadge level={selected.urgency_level} />
                            <span className="font-semibold text-fg">
                                {needLabel(selected.need_type)}
                            </span>
                        </div>
                        <p className="mt-1 flex items-center gap-1 text-sm text-muted">
                            <MapPin size={14} aria-hidden="true" className="shrink-0" />
                            <span className="break-words">{selected.extraction?.location}</span>
                        </p>
                        <button
                            type="button"
                            onClick={() => onOpen(selected.id)}
                            className="btn-primary mt-2 w-full"
                        >
                            Open details
                        </button>
                    </div>
                )}
            </div>
            <p className="text-sm text-muted">
                {placed.length} request{placed.length === 1 ? '' : 's'} and {resources.length}{' '}
                resource{resources.length === 1 ? '' : 's'} shown.
                {resourceError && ` Couldn't load the resources: ${resourceError}`}
            </p>
            <ul aria-label="Legend" className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
                <li className="flex items-center gap-1.5">
                    <span
                        aria-hidden="true"
                        className="flex h-6 w-6 items-center justify-center rounded-full border-2 border-u1 bg-elevated text-[10px] font-bold text-fg"
                    >
                        U1
                    </span>
                    A request, with its urgency
                </li>
                <li className="flex items-center gap-1.5">
                    <span
                        aria-hidden="true"
                        className="h-5 w-5 rounded-md border-2 border-control bg-elevated"
                    />
                    A resource
                </li>
            </ul>

            <section aria-labelledby="unplaced-title" className="space-y-2">
                <h3 id="unplaced-title" className="text-sm font-semibold text-fg">
                    No place on the map ({unplaced.length})
                </h3>
                {unplaced.length > 0 ? (
                    <QueueList
                        rows={unplaced}
                        selectedId={selectedId}
                        heldIds={heldIds}
                        onOpen={onOpen}
                        label="No place on the map"
                    />
                ) : (
                    <p className="text-sm text-muted">Every request in this list has a place.</p>
                )}
            </section>

            <details className="rounded-lg border border-line p-3">
                <summary className="min-h-11 cursor-pointer py-2.5 text-sm font-semibold text-fg">
                    Everything on the map, as a list
                </summary>
                <div className="mt-2 space-y-4">
                    <QueueList
                        rows={placed}
                        selectedId={selectedId}
                        heldIds={heldIds}
                        onOpen={onOpen}
                        label="Requests on the map"
                    />
                    <ul aria-label="Resources on the map" className="space-y-1 text-sm">
                        {resources.map((res) => (
                            <li key={res.id} className="text-fg">
                                {res.provider_name}{' '}
                                <span className="text-muted">
                                    · {res.resource_type} · {res.quantity_available} units ·{' '}
                                    {res.location_name}
                                </span>
                            </li>
                        ))}
                    </ul>
                </div>
            </details>
        </div>
    );
}
