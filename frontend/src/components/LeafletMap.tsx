import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import './LeafletMap.css';
import {
    MUMBAI_CENTER,
    MUMBAI_ZOOM,
    SERVICE_REGION,
    TILE_ATTRIBUTION,
    TILE_URL,
    type Pin,
} from '../utils/map';
import usePrefersReducedMotion from '../utils/usePrefersReducedMotion';

// Fitting the pins: room round the edge for a pin, and never closer than street level.
const FIT_PADDING_PX = 32;
const FIT_MAX_ZOOM = 15;
// The service region at this zoom fills a small map; further out shows nothing of use.
const MIN_ZOOM = 10;

/**
 * The pin's element, built as text: Leaflet's divIcon, bindPopup and bindTooltip set innerHTML
 * when given a string, so a reporter's words never go to them as one (ADR 0038).
 */
function pinElement(pin: Pin, selected: boolean): HTMLElement {
    const node = document.createElement('span');
    node.className = `map-pin map-pin-${pin.kind}${pin.tone ? ` map-pin-${pin.tone}` : ''}${
        selected ? ' map-pin-selected' : ''
    }`;
    node.textContent = pin.label;
    node.setAttribute('role', 'img');
    node.setAttribute('aria-label', pin.name);
    return node;
}
const pinKey = (pin: Pin, selected: boolean) =>
    [pin.kind, pin.label, pin.name, pin.tone, selected].join('\u0000');

/**
 * A Leaflet map (1.9, no React binding): Stadia's dark tiles, pins, and dashed straight lines.
 * Loaded lazily (utils/map's LeafletMap). It fits the pins once, when the first arrive, or shows
 * Mumbai; later refreshes don't move it, and pins are updated in place by id, so a refresh doesn't
 * take the focus from a pin. Panning stops at the service region. Without motion if the visitor
 * asked for less. `small`: one finger scrolls the page, two move the map; the wheel scrolls too.
 * If tiles fail (quota, authentication, offline), the pins stay, on the canvas colour.
 */
export default function LeafletMap({
    pins,
    lines = [],
    selectedId = null,
    onSelect,
    small = false,
    className = '',
}: {
    pins: Pin[];
    /** Dashed straight lines, each [from, to] */
    lines?: [[number, number], [number, number]][];
    selectedId?: string | null;
    onSelect?: (pin: Pin) => void;
    small?: boolean;
    className?: string;
}) {
    const container = useRef<HTMLDivElement>(null);
    const map = useRef<L.Map | null>(null);
    const markers = useRef(new Map<string, { marker: L.Marker; key: string }>());
    const lineLayer = useRef<L.LayerGroup | null>(null);
    const fitted = useRef(false);
    const select = useRef(onSelect);
    const [tilesFailed, setTilesFailed] = useState(false);
    const reduced = usePrefersReducedMotion();
    // Read once, when the map is made.
    const options = useRef({ reduced, small });
    useEffect(() => {
        select.current = onSelect;
    });

    useEffect(() => {
        const { reduced: still, small: inPage } = options.current;
        const [minLat, maxLat, minLng, maxLng] = SERVICE_REGION;
        const m = L.map(container.current!, {
            maxBounds: L.latLngBounds([minLat, minLng], [maxLat, maxLng]),
            maxBoundsViscosity: 1,
            minZoom: MIN_ZOOM,
            zoomAnimation: !still,
            fadeAnimation: !still,
            markerZoomAnimation: !still,
            // In the page: one finger scrolls it; two fingers pan and zoom (touchZoom).
            dragging: !(inPage && L.Browser.touch),
            scrollWheelZoom: !inPage,
        }).setView(MUMBAI_CENTER, MUMBAI_ZOOM);
        const tiles = L.tileLayer(TILE_URL, {
            attribution: TILE_ATTRIBUTION,
            maxZoom: 20,
            // The pages send no Referer at all; Stadia's domain authentication needs the origin.
            // strict-origin sends only that, never the path (/requests/…).
            referrerPolicy: 'strict-origin',
        }).addTo(m);
        // Hidden, not removed: the attribution stays with the layer.
        tiles.on('tileerror', () => {
            tiles.setOpacity(0);
            setTilesFailed(true);
        });
        lineLayer.current = L.layerGroup().addTo(m);
        map.current = m;
        const placed = markers.current;
        return () => {
            m.remove();
            map.current = null;
            placed.clear();
            fitted.current = false;
        };
    }, []);

    useEffect(() => {
        const m = map.current;
        if (!m) return;
        const placed = markers.current;
        const ids = new Set(pins.map((p) => p.id));
        for (const [id, { marker }] of placed)
            if (!ids.has(id)) {
                marker.remove();
                placed.delete(id);
            }
        for (const pin of pins) {
            const selected = pin.id === selectedId;
            const key = pinKey(pin, selected);
            const icon = () =>
                L.divIcon({
                    html: pinElement(pin, selected),
                    className: 'map-pin-wrap',
                    iconSize: [32, 32],
                    iconAnchor: [16, 16],
                });
            const known = placed.get(pin.id);
            if (!known) {
                const marker = L.marker([pin.lat, pin.lng], {
                    icon: icon(),
                    keyboard: true, // focusable
                    title: pin.name,
                    riseOnHover: true,
                })
                    .on('click', () => select.current?.(pin))
                    // Leaflet's Enter only opens a bound popup, and we bind none: a pin is a button.
                    .on('keypress', (e) => {
                        const key = (e as L.LeafletKeyboardEvent).originalEvent;
                        if (key.key !== 'Enter' && key.key !== ' ') return;
                        key.preventDefault();
                        select.current?.(pin);
                    })
                    .addTo(m);
                placed.set(pin.id, { marker, key });
            } else {
                known.marker.setLatLng([pin.lat, pin.lng]);
                if (known.key !== key) {
                    known.marker.setIcon(icon());
                    known.marker.options.title = pin.name;
                    known.key = key;
                }
            }
        }
        lineLayer.current?.clearLayers();
        for (const line of lines)
            L.polyline(line, { className: 'map-line', interactive: false }).addTo(
                lineLayer.current!,
            );
        if (!fitted.current && pins.length > 0) {
            fitted.current = true;
            m.fitBounds(L.latLngBounds(pins.map((p) => [p.lat, p.lng])), {
                padding: [FIT_PADDING_PX, FIT_PADDING_PX],
                maxZoom: FIT_MAX_ZOOM,
                animate: false, // no fly-to, ever
            });
        }
    }, [pins, lines, selectedId]);

    return (
        <div
            className={`relative overflow-hidden rounded-lg border border-line bg-canvas ${className}`}
        >
            <div ref={container} className="h-full w-full bg-canvas" data-testid="leaflet-map" />
            {tilesFailed && (
                <p
                    role="status"
                    className="pointer-events-none absolute left-2 top-2 z-[1000] rounded-md bg-elevated px-2 py-1 text-xs text-fg"
                >
                    Map tiles unavailable
                </p>
            )}
        </div>
    );
}
