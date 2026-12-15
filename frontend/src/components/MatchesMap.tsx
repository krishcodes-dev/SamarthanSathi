import { Suspense, useEffect, useMemo, useState } from 'react';
import api, {
    type CrisisRequest,
    type Resource,
    type ResourceMatch,
    type ResourceType,
} from '../api/client';
import { LeafletMap, storedPlace, type Pin } from '../utils/map';
import { levelCode, urgencyStyle } from '../utils/urgency';

// How many matches the small map shows: the top of the ranking, numbered as in the list.
const MAPPED_MATCHES = 3;

/**
 * The request and its top matches on a small map: the request's pin, the matches as numbered
 * squares (1, 2, 3, as in the list beside it), and dashed straight lines between them. The
 * distances are the API's, in the list; the lines are not routes and there are no ETAs. The
 * matches' places come from the resources API (a dispatcher can read it); a request without stored
 * coordinates gets no map.
 */
export default function MatchesMap({
    request,
    matches,
}: {
    request: CrisisRequest;
    matches: ResourceMatch[];
}) {
    const need = request.extraction?.need_type as ResourceType | undefined;
    // null until the places are in: the map fits its pins once, so it waits for all of them.
    const [resources, setResources] = useState<Resource[] | null>(null);
    useEffect(() => {
        if (need) api.listResources(need).then(setResources, () => setResources([]));
    }, [need]);

    const at = storedPlace(request.extraction);
    const top = matches.slice(0, MAPPED_MATCHES);
    const { pins, lines } = useMemo(() => {
        if (!at) return { pins: [], lines: [] };
        const code = levelCode(request.urgency_analysis?.level);
        const pins: Pin[] = [
            {
                id: request.id,
                kind: 'request',
                lat: at[0],
                lng: at[1],
                label: code ?? 'U?',
                name: `This request, ${urgencyStyle(code).label}: ${request.extraction?.location ?? ''}`,
                tone: code?.toLowerCase(),
            },
        ];
        const lines: [[number, number], [number, number]][] = [];
        top.forEach((m, i) => {
            const res = resources?.find((r) => r.id === m.resource_id);
            if (!res) return;
            pins.push({
                id: m.resource_id,
                kind: 'resource',
                lat: res.latitude,
                lng: res.longitude,
                label: String(i + 1),
                name: `Rank ${i + 1}: ${m.provider_name}, ${m.distance_km.toFixed(1)} km`,
            });
            lines.push([at, [res.latitude, res.longitude]]);
        });
        return { pins, lines };
        // at is derived from request.extraction
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [request, top.map((m) => m.resource_id).join(), resources]);

    if (!at)
        return <p className="text-sm text-muted">No place on the map: the place wasn't found.</p>;
    const loading = (
        <p className="flex h-56 items-center justify-center rounded-lg border border-line text-sm text-muted">
            Loading the map…
        </p>
    );
    return (
        <figure className="space-y-1">
            <div role="region" aria-label="Map of this request and its top matches">
                {resources ? (
                    <Suspense fallback={loading}>
                        <LeafletMap pins={pins} lines={lines} small className="h-56" />
                    </Suspense>
                ) : (
                    loading
                )}
            </div>
            <figcaption className="text-xs text-muted">
                The request and its top {top.length} matches, numbered as in the list. Straight-line
                distance, not a route.
            </figcaption>
        </figure>
    );
}
