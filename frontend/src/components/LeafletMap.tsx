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

// Fitting the pins: room round the edge for a whole pin (the largest is 36 px), more on the left
// for the zoom control (top left, about 44 px from the edge) and at the foot for the attribution;
// never closer than street level.
const FIT_PADDING_TOP_LEFT: [number, number] = [64, 32];
const FIT_PADDING_BOTTOM_RIGHT: [number, number] = [32, 40];
const FIT_MAX_ZOOM = 15;
// Requests always sit above resources: in a pane of their own over Leaflet's marker pane (600).
// A zIndexOffset isn't enough: Leaflet stacks markers by their screen y, which at street zoom
// runs to tens of thousands of pixels across the service region.
const REQUEST_PANE = 'requests';
const REQUEST_PANE_Z = 650;
// Pin sizes: a request is the larger, a resource the quieter; a ranked resource holds its number.
const SIZE = { request: 36, resource: 22, ranked: 28 } as const;
// Tile errors with no tile loaded in between before the map says tiles are unavailable: a blip
// costs a tile or two; a refused key or no network fails every one. A load clears it.
export const TILE_ERRORS_BEFORE_NOTICE = 3;

// The resource pin's glyph, a box (lucide's "package", ISC), drawn as SVG elements.
const BOX_GLYPH: [string, Record<string, string>][] = [
    [
        'path',
        {
            d: 'M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z',
        },
    ],
    ['path', { d: 'M12 22V12' }],
    ['polyline', { points: '3.29 7 12 12 20.71 7' }],
    ['path', { d: 'm7.5 4.27 9 5.15' }],
];
const SVG_NS = 'http://www.w3.org/2000/svg';

/** The box glyph, built with createElementNS and setAttribute: no markup string anywhere. */
function boxGlyph(): SVGSVGElement {
    const svg = document.createElementNS(SVG_NS, 'svg');
    for (const [name, value] of Object.entries({
        viewBox: '0 0 24 24',
        width: '12',
        height: '12',
        fill: 'none',
        stroke: 'currentColor',
        'stroke-width': '2.5',
        'stroke-linecap': 'round',
        'stroke-linejoin': 'round',
        'aria-hidden': 'true',
    }))
        svg.setAttribute(name, value);
    for (const [tag, attributes] of BOX_GLYPH) {
        const part = document.createElementNS(SVG_NS, tag);
        for (const [name, value] of Object.entries(attributes)) part.setAttribute(name, value);
        svg.appendChild(part);
    }
    return svg;
}

const pinSize = (pin: Pin) =>
    pin.kind === 'request' ? SIZE.request : pin.label ? SIZE.ranked : SIZE.resource;
// The service region at this zoom fills a small map; further out shows nothing of use.
const MIN_ZOOM = 10;

/**
 * The pin's element, built as text: Leaflet's divIcon, bindPopup and bindTooltip set innerHTML
 * when given a string, so a reporter's words never go to them as one (ADR 0038).
 */
function pinElement(pin: Pin, selected: boolean): HTMLElement {
    const node = document.createElement('span');
    node.className = `map-pin map-pin-${pin.kind}${pin.tone ? ` map-pin-${pin.tone}` : ''}${
        pin.kind === 'resource' && pin.label ? ' map-pin-ranked' : ''
    }${selected ? ' map-pin-selected' : ''}`;
    // A resource without a rank shows its glyph; everything else, its label as text.
    if (pin.kind === 'resource' && !pin.label) node.appendChild(boxGlyph());
    else node.textContent = pin.label;
    node.setAttribute('role', 'img');
    node.setAttribute('aria-label', pin.name);
    return node;
}
const pinKey = (pin: Pin, selected: boolean) =>
    [pin.kind, pin.label, pin.name, pin.tone, selected].join('\u0000');

/**
 * A Leaflet map (1.9, no React binding): Stadia's dark tiles, pins, and dashed straight lines.
 * Loaded lazily (utils/map's LeafletMap). It fits `fit` (by default every pin) once, when the
 * first points arrive, or shows Mumbai; later refreshes don't move it, and pins are updated in
 * place by id, so a refresh doesn't take the focus from a pin or remount the map. A change of
 * `refit` fits again (the "Fit to pins" button). Requests sit above resources. Panning stops at the
 * service region. Without motion if the visitor asked for less. `small`: one finger scrolls the
 * page, two move the map; the wheel scrolls too. If tiles keep failing (quota, authentication,
 * offline), the pins stay, on the canvas colour, until a tile loads again.
 */
export default function LeafletMap({
    pins,
    lines = [],
    selectedId = null,
    onSelect,
    fit,
    refit = 0,
    small = false,
    className = '',
}: {
    pins: Pin[];
    /** Dashed straight lines, each [from, to] */
    lines?: [[number, number], [number, number]][];
    selectedId?: string | null;
    onSelect?: (pin: Pin) => void;
    /** The points to fit, if not every pin */
    fit?: [number, number][];
    /** Bump it to fit the points again */
    refit?: number;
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
        // Hidden, not removed: the attribution stays with the layer, and it keeps trying, so the
        // first tile that loads again brings it back.
        let errors = 0;
        tiles.on('tileerror', () => {
            errors += 1;
            if (errors < TILE_ERRORS_BEFORE_NOTICE) return;
            tiles.setOpacity(0);
            setTilesFailed(true);
        });
        tiles.on('tileload', () => {
            errors = 0;
            tiles.setOpacity(1);
            setTilesFailed(false);
        });
        m.createPane(REQUEST_PANE).style.zIndex = String(REQUEST_PANE_Z);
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
            const size = pinSize(pin);
            const icon = () =>
                L.divIcon({
                    html: pinElement(pin, selected),
                    className: 'map-pin-wrap',
                    iconSize: [size, size],
                    iconAnchor: [size / 2, size / 2],
                });
            const known = placed.get(pin.id);
            if (!known) {
                const marker = L.marker([pin.lat, pin.lng], {
                    icon: icon(),
                    keyboard: true, // focusable
                    title: pin.name,
                    riseOnHover: true,
                    pane: pin.kind === 'request' ? REQUEST_PANE : 'markerPane',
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
                    known.marker.getElement()?.setAttribute('title', pin.name);
                    known.key = key;
                }
            }
        }
        lineLayer.current?.clearLayers();
        for (const line of lines)
            L.polyline(line, { className: 'map-line', interactive: false }).addTo(
                lineLayer.current!,
            );
    }, [pins, lines, selectedId]);

    // The points to fit: given, or every pin. Fitted once, when the first arrive; again only when
    // `refit` changes (a person asked), never on a refresh.
    const points = fit ?? pins.map((p): [number, number] => [p.lat, p.lng]);
    const latest = useRef(points);
    useEffect(() => {
        latest.current = points;
    });
    const fitNow = () => {
        const m = map.current;
        if (!m || latest.current.length === 0) return false;
        m.fitBounds(L.latLngBounds(latest.current), {
            paddingTopLeft: FIT_PADDING_TOP_LEFT,
            paddingBottomRight: FIT_PADDING_BOTTOM_RIGHT,
            maxZoom: FIT_MAX_ZOOM,
            animate: false, // no fly-to, ever
        });
        return true;
    };
    useEffect(() => {
        if (!fitted.current) fitted.current = fitNow();
    });
    useEffect(() => {
        if (refit) fitNow(); // the latest points, through the ref
    }, [refit]);

    return (
        <div
            className={`relative overflow-hidden rounded-lg border border-line bg-canvas ${className}`}
        >
            <div ref={container} className="h-full w-full bg-canvas" data-testid="leaflet-map" />
            {/* Below Leaflet's zoom buttons, not over them */}
            {tilesFailed && (
                <p
                    role="status"
                    className="pointer-events-none absolute left-2 top-20 z-[1000] rounded-md bg-elevated px-2 py-1 text-xs text-fg"
                >
                    Map tiles unavailable
                </p>
            )}
        </div>
    );
}
