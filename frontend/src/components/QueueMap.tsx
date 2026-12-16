import { Suspense, useEffect, useMemo, useState } from 'react';
import { Maximize, MapPin, Package, X } from 'lucide-react';
import api, { type QueueItem, type Resource } from '../api/client';
import { LeafletMap, storedPlace, type Pin } from '../utils/map';
import { needLabel } from '../utils/resources';
import { levelCode, urgencyStyle } from '../utils/urgency';
import QueueList from './QueueList';
import UrgencyBadge from './UrgencyBadge';

// Requests at the same stored coordinates share one pin: the same place, to about a metre.
const SAME_PLACE_DECIMALS = 5;
const placeKey = (at: [number, number]) => at.map((v) => v.toFixed(SAME_PLACE_DECIMALS)).join(',');

/**
 * The queue on a map: each request with stored coordinates as a circle with its U-number, drawn
 * above the resources (smaller grey squares with a box glyph, from the resources API, hidden by
 * "Show resources"). Requests at the same place merge into one pin with their count. Selecting a
 * pin selects the request (or the place's first), as its row does, and a card over the map lists
 * it with "Open details". The map fits the request pins (or else the resources, or else Mumbai)
 * once; "Fit to pins" fits again. A request without coordinates is never placed at a guess:
 * listed under the map, or (`beside`, when the list is next to the map) left to that list.
 * Everything on the map is also in a list.
 */
export default function QueueMap({
    rows,
    selectedId,
    heldIds,
    onSelect,
    onOpen,
    showResources = true,
    onShowResources,
    resourcesVersion = 0,
    beside = false,
    empty = null,
}: {
    rows: QueueItem[];
    selectedId: string | null;
    heldIds: string[];
    /** A pin (or a row beside) was chosen; null closes its card */
    onSelect: (id: string | null) => void;
    onOpen: (id: string) => void;
    showResources?: boolean;
    onShowResources?: (on: boolean) => void;
    /** Bump it to fetch the resources again (a resource_changed event): the map stays mounted */
    resourcesVersion?: number;
    /** The queue's list is beside the map: no lists of requests under it, and the map is taller */
    beside?: boolean;
    /** Said over the map when there is nothing to show, e.g. "No open requests" */
    empty?: string | null;
}) {
    const [resources, setResources] = useState<Resource[]>([]);
    const [resourceError, setResourceError] = useState<string | null>(null);
    const [refit, setRefit] = useState(0);
    useEffect(() => {
        api.listResources().then(
            (list) => {
                setResources(list);
                setResourceError(null);
            },
            (e: Error) => setResourceError(e.message),
        );
    }, [resourcesVersion]);

    const placed = rows.filter((r) => storedPlace(r.extraction));
    const unplaced = rows.filter((r) => !storedPlace(r.extraction));
    // The requests by place, in the queue's order (most urgent first), and each place's pin id:
    // the request's own id when it is alone there.
    const places = useMemo(() => {
        const byPlace = new Map<string, QueueItem[]>();
        for (const r of rows) {
            const at = storedPlace(r.extraction);
            if (!at) continue;
            const key = placeKey(at);
            byPlace.set(key, [...(byPlace.get(key) ?? []), r]);
        }
        return [...byPlace.entries()].map(([key, group]) => ({
            id: group.length === 1 ? group[0].id : `place:${key}`,
            at: storedPlace(group[0].extraction)!,
            group,
        }));
    }, [rows]);
    const shownResources = useMemo(
        () => (showResources ? resources : []),
        [showResources, resources],
    );

    const pins = useMemo<Pin[]>(
        () => [
            ...places.map(({ id, at, group }) => {
                const [first] = group;
                const code = levelCode(first.urgency_level);
                const place = first.extraction?.location || 'place not identified';
                const each = (r: QueueItem) =>
                    `${urgencyStyle(r.urgency_level).label}: ${needLabel(r.need_type)}`;
                return {
                    id,
                    kind: 'request' as const,
                    lat: at[0],
                    lng: at[1],
                    label: group.length === 1 ? (code ?? 'U?') : String(group.length),
                    name:
                        group.length === 1
                            ? `${each(first)}, ${place}`
                            : `${group.length} requests at ${place}: ${group.map(each).join('; ')}`,
                    tone: code?.toLowerCase(), // the most urgent there
                };
            }),
            ...shownResources.map((res) => ({
                id: `resource-${res.id}`,
                kind: 'resource' as const,
                lat: res.latitude,
                lng: res.longitude,
                label: '',
                name: `Resource: ${res.provider_name}, ${res.resource_type}, ${res.quantity_available} units`,
            })),
        ],
        [places, shownResources],
    );
    // Fit the requests; with none, the resources; with neither, the map shows Mumbai.
    const fit = useMemo<[number, number][]>(
        () =>
            places.length > 0
                ? places.map((p) => p.at)
                : shownResources.map((r) => [r.latitude, r.longitude]),
        [places, shownResources],
    );
    const chosen = places.find((p) => p.group.some((r) => r.id === selectedId));
    const pinFor = new Map(places.map((p) => [p.id, p.group[0].id]));

    const legendRequest = (
        <span
            aria-hidden="true"
            className="flex h-6 w-6 items-center justify-center rounded-full border-2 border-u1 bg-elevated text-[10px] font-bold text-fg"
        >
            U1
        </span>
    );

    return (
        <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="flex min-h-8 cursor-pointer items-center gap-2 text-sm text-fg">
                    <input
                        type="checkbox"
                        checked={showResources}
                        onChange={(e) => onShowResources?.(e.target.checked)}
                        className="h-4 w-4"
                    />
                    Show resources
                </label>
                <button
                    type="button"
                    onClick={() => setRefit((n) => n + 1)}
                    className="btn-secondary min-h-8 px-3"
                >
                    <Maximize size={14} aria-hidden="true" />
                    Fit to pins
                </button>
            </div>
            <div role="region" aria-label="Map of the queue" className="relative">
                <Suspense
                    fallback={
                        <p
                            className={`flex items-center justify-center rounded-lg border border-line text-sm text-muted ${beside ? 'h-[calc(100vh-14rem)] min-h-96' : 'h-[60vh] min-h-80'}`}
                        >
                            Loading the map…
                        </p>
                    }
                >
                    <LeafletMap
                        pins={pins}
                        selectedId={chosen?.id ?? null}
                        fit={fit}
                        refit={refit}
                        onSelect={(pin) => {
                            const id = pinFor.get(pin.id);
                            if (pin.kind === 'request' && id) onSelect(id);
                        }}
                        className={beside ? 'h-[calc(100vh-14rem)] min-h-96' : 'h-[60vh] min-h-80'}
                    />
                </Suspense>
                {empty && (
                    <p className="pointer-events-none absolute left-1/2 top-3 z-[1000] -translate-x-1/2 rounded-lg border border-line bg-elevated px-3 py-1.5 text-sm font-medium text-fg shadow-lg">
                        {empty}
                    </p>
                )}
                {chosen && (
                    // A React card over the map, not a Leaflet popup: its text is never HTML.
                    <div className="absolute bottom-8 left-2 right-2 z-[1000] max-h-[60%] overflow-y-auto rounded-lg border border-line bg-elevated p-3 shadow-lg sm:right-auto sm:w-80">
                        <div className="flex items-start gap-2">
                            <p className="flex min-w-0 flex-1 items-center gap-1 text-sm text-muted">
                                <MapPin size={14} aria-hidden="true" className="shrink-0" />
                                <span className="break-words">
                                    {chosen.group.length > 1 && (
                                        <strong className="text-fg">
                                            {chosen.group.length} requests at{' '}
                                        </strong>
                                    )}
                                    {chosen.group[0].extraction?.location}
                                </span>
                            </p>
                            <button
                                type="button"
                                onClick={() => onSelect(null)}
                                aria-label="Close the card"
                                className="btn-ghost -mr-1 -mt-1 min-h-8 px-2"
                            >
                                <X size={16} aria-hidden="true" />
                            </button>
                        </div>
                        <ul className="mt-2 space-y-3">
                            {chosen.group.map((r) => (
                                <li key={r.id}>
                                    <div className="flex flex-wrap items-center gap-2">
                                        <UrgencyBadge level={r.urgency_level} small />
                                        <span className="font-semibold text-fg">
                                            {needLabel(r.need_type)}
                                        </span>
                                    </div>
                                    <button
                                        type="button"
                                        onClick={() => onOpen(r.id)}
                                        aria-label={
                                            chosen.group.length > 1
                                                ? `Open details: ${urgencyStyle(r.urgency_level).label}, ${needLabel(r.need_type)}`
                                                : undefined
                                        }
                                        // One teal button per view: several requests here, none.
                                        className={`${chosen.group.length > 1 ? 'btn-secondary' : 'btn-primary'} mt-2 min-h-9 w-full`}
                                    >
                                        Open details
                                    </button>
                                </li>
                            ))}
                        </ul>
                    </div>
                )}
            </div>
            <p className="text-sm text-muted">
                {placed.length} request{placed.length === 1 ? '' : 's'}
                {showResources
                    ? ` and ${resources.length} resource${resources.length === 1 ? '' : 's'} shown.`
                    : ' shown; resources hidden.'}
                {resourceError && ` Couldn't load the resources: ${resourceError}`}
            </p>
            <ul aria-label="Legend" className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
                <li className="flex items-center gap-1.5">
                    {legendRequest}A request, with its urgency
                </li>
                <li className="flex items-center gap-1.5">
                    <span
                        aria-hidden="true"
                        className="flex h-6 w-6 items-center justify-center rounded-full border-2 border-fg bg-elevated text-[10px] font-bold text-fg"
                    >
                        2
                    </span>
                    Requests at one place, with their count
                </li>
                <li className="flex items-center gap-1.5">
                    <span
                        aria-hidden="true"
                        className="flex h-5 w-5 items-center justify-center rounded border border-canvas bg-control text-canvas"
                    >
                        <Package size={12} strokeWidth={2.5} />
                    </span>
                    A resource
                </li>
            </ul>

            {beside ? (
                unplaced.length > 0 && (
                    <p className="text-sm text-muted">
                        {unplaced.length} request{unplaced.length === 1 ? ' has' : 's have'} no
                        place on the map: {unplaced.length === 1 ? "it's" : "they're"} in the list.
                    </p>
                )
            ) : (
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
                        <p className="text-sm text-muted">
                            Every request in this list has a place.
                        </p>
                    )}
                </section>
            )}

            <details className="rounded-lg border border-line p-3">
                <summary className="min-h-11 cursor-pointer py-2.5 text-sm font-semibold text-fg">
                    Everything on the map, as a list
                </summary>
                <div className="mt-2 space-y-4">
                    {!beside && (
                        <QueueList
                            rows={placed}
                            selectedId={selectedId}
                            heldIds={heldIds}
                            onOpen={onOpen}
                            label="Requests on the map"
                        />
                    )}
                    <ul aria-label="Resources on the map" className="space-y-1 text-sm">
                        {shownResources.map((res) => (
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
