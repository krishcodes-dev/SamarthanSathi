// The maps, with the real Leaflet: jsdom lays nothing out, so the containers get a size here.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, expect, test, vi } from 'vitest';
import { fakeApi, type Sent } from '../test/fakeApi';
import { asRequest, crisisRequest, match, queueItem, resource } from '../test/data';
import L from 'leaflet';
import { TILE_ERRORS_BEFORE_NOTICE } from './LeafletMap';
import MatchesMap, { SentFromMap } from './MatchesMap';
import QueueMap from './QueueMap';

const SIZE = { clientWidth: 800, clientHeight: 600 };
const saved = Object.keys(SIZE).map(
    (key) => [key, Object.getOwnPropertyDescriptor(HTMLElement.prototype, key)] as const,
);
beforeAll(() => {
    for (const [key, value] of Object.entries(SIZE))
        Object.defineProperty(HTMLElement.prototype, key, { configurable: true, get: () => value });
});
afterAll(() => {
    for (const [key, descriptor] of saved)
        if (descriptor) Object.defineProperty(HTMLElement.prototype, key, descriptor);
});

const XSS = '<img src=x onerror=alert(1)>';
const placed = (id: string, location: string, lat = 19.05, lng = 72.84, level = 'U1 - Critical') =>
    queueItem({ location, latitude: lat, longitude: lng }, { id, urgency_level: level });
const RESOURCES = [
    resource(),
    resource({ id: 'r-2', provider_name: 'Second Hospital', latitude: 19.1, longitude: 72.9 }),
];

function serveResources(list = RESOURCES) {
    return fakeApi((req: Sent) =>
        req.url.endsWith('/resources') ? { status: 200, data: list } : { status: 200, data: {} },
    );
}
// Every pin, requests first: they live in a pane of their own, drawn above (and after) the rest.
const pins = async () => {
    const all = await screen.findAllByRole('img', { name: /./ });
    const isRequest = (p: HTMLElement) => !!p.closest('.leaflet-requests-pane');
    return [...all.filter(isRequest), ...all.filter((p) => !isRequest(p))];
};

test('pins come only from stored coordinates; the rest are listed as having no place', async () => {
    serveResources();
    const rows = [
        placed('a', 'Bandra Station', 19.05, 72.84, 'U1 - Critical'),
        placed('b', 'Kurla', 19.07, 72.88, 'U3 - Medium'),
        // A place named, but never geocoded: no pin at a guess.
        queueItem({ location: 'somewhere near the market' }, { id: 'c' }),
    ];
    render(
        <QueueMap rows={rows} selectedId={null} heldIds={[]} onSelect={vi.fn()} onOpen={vi.fn()} />,
    );
    await waitFor(async () => expect(await pins()).toHaveLength(4));
    const names = (await pins()).map((p) => p.getAttribute('aria-label'));
    expect(names).toEqual([
        'U1 Critical: Medical, Bandra Station',
        'U3 Medium: Medical, Kurla',
        'Resource: Sion Hospital, medical, 4 units',
        'Resource: Second Hospital, medical, 4 units',
    ]);
    expect((await pins()).slice(0, 2).map((p) => p.textContent)).toEqual(['U1', 'U3']);
    expect(screen.getByText('2 requests and 2 resources shown.')).toBeInTheDocument();
    const unplaced = within(screen.getByRole('list', { name: 'No place on the map' }));
    expect(screen.getByRole('heading', { name: 'No place on the map (1)' })).toBeInTheDocument();
    expect(unplaced.getAllByRole('button')).toHaveLength(1);
    expect(unplaced.getByText('somewhere near the market')).toBeInTheDocument();
    // Everything on the map is in a list too.
    expect(
        within(screen.getByRole('list', { name: 'Requests on the map' })).getAllByRole('button'),
    ).toHaveLength(2);
    expect(
        within(screen.getByRole('list', { name: 'Resources on the map' })).getAllByRole('listitem'),
    ).toHaveLength(2);
    // Pins are focusable.
    for (const pin of await pins()) expect(pin.closest('[tabindex="0"]')).not.toBeNull();
});

test('a location written as HTML shows on the map as plain text', async () => {
    serveResources([]);
    const alert = vi.spyOn(window, 'alert').mockImplementation(() => {});
    const onSelect = vi.fn();
    const rows = [placed('a', XSS)];
    const { rerender } = render(
        <QueueMap
            rows={rows}
            selectedId={null}
            heldIds={[]}
            onSelect={onSelect}
            onOpen={vi.fn()}
        />,
    );
    const [pin] = await pins();
    expect(pin).toHaveAccessibleName(`U1 Critical: Medical, ${XSS}`);
    expect(pin.textContent).toBe('U1');
    expect(pin.closest('[title]')).toHaveAttribute('title', `U1 Critical: Medical, ${XSS}`);

    // Selecting the pin selects the request, and its card shows the place as text.
    fireEvent.click(pin);
    expect(onSelect).toHaveBeenCalledWith('a');
    rerender(
        <QueueMap rows={rows} selectedId="a" heldIds={[]} onSelect={onSelect} onOpen={vi.fn()} />,
    );
    expect(screen.getByRole('button', { name: 'Open details' })).toBeInTheDocument();
    expect(screen.getAllByText(XSS).length).toBeGreaterThan(0);
    expect(document.querySelector('img[src="x"]')).toBeNull();
    expect(alert).not.toHaveBeenCalled();
});

test('Open details on the pin card opens the request', async () => {
    serveResources([]);
    const onOpen = vi.fn();
    render(
        <QueueMap
            rows={[placed('a', 'Kurla')]}
            selectedId="a"
            heldIds={[]}
            onSelect={vi.fn()}
            onOpen={onOpen}
        />,
    );
    await userEvent.click(await screen.findByRole('button', { name: 'Open details' }));
    expect(onOpen).toHaveBeenCalledWith('a');
});

test("the request's matches are numbered on the map as in the list, joined by straight lines", async () => {
    serveResources();
    const request = asRequest(placed('a', 'Bandra Station'));
    const ranked = [
        { ...match(4), resource_id: 'r-2', provider_name: 'Second Hospital', distance_km: 3.2 },
        { ...match(4), provider_name: 'Sion Hospital', distance_km: 5 },
    ];
    render(<MatchesMap request={request} matches={ranked} />);
    await waitFor(async () => expect(await pins()).toHaveLength(3));
    expect((await pins()).map((p) => [p.textContent, p.getAttribute('aria-label')])).toEqual([
        ['U1', 'This request, U1 Critical: Bandra Station'],
        ['1', 'Rank 1: Second Hospital, 3.2 km'],
        ['2', 'Rank 2: Sion Hospital, 5.0 km'],
    ]);
    expect(document.querySelectorAll('path.map-line')).toHaveLength(2);
    expect(screen.getByText(/Straight-line distance, not a route\./)).toBeInTheDocument();
    expect(screen.queryByText(/min|ETA/)).toBeNull();
});

test('a request without stored coordinates gets no map', () => {
    serveResources();
    render(
        <MatchesMap request={asRequest(queueItem({ location: 'Kurla' }))} matches={[match(4)]} />,
    );
    expect(screen.getByText(/No place on the map/)).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: /Map of/ })).toBeNull();
});

test('tiles that keep failing say so, keep the pins, and heal on the next load', async () => {
    serveResources([]);
    render(
        <QueueMap
            rows={[placed('a', 'Kurla')]}
            selectedId={null}
            heldIds={[]}
            onSelect={vi.fn()}
            onOpen={vi.fn()}
        />,
    );
    await pins();
    const tiles = [...document.querySelectorAll<HTMLImageElement>('img.leaflet-tile')];
    expect(tiles.length).toBeGreaterThan(TILE_ERRORS_BEFORE_NOTICE);
    expect(tiles[0].src).toMatch(/^https:\/\/tiles\.stadiamaps\.com\/tiles\/alidade_smooth_dark\//);
    expect(tiles[0].referrerPolicy).toBe('strict-origin'); // set as a property by Leaflet
    // A blip: fewer errors than the threshold, or errors with a load between, say nothing.
    fireEvent.error(tiles[0]);
    fireEvent.load(tiles[1]);
    fireEvent.error(tiles[2]);
    expect(screen.queryByText('Map tiles unavailable')).toBeNull();
    for (const tile of tiles.slice(3, 3 + TILE_ERRORS_BEFORE_NOTICE)) fireEvent.error(tile);
    // Below the zoom buttons (top left), not over them
    expect(await screen.findByText('Map tiles unavailable')).toHaveClass('left-2', 'top-20');
    expect(await pins()).toHaveLength(1);
    // The attribution stays, with Stadia's links.
    const credit = document.querySelector('.leaflet-control-attribution')!;
    expect(credit).toHaveTextContent('© Stadia Maps © OpenMapTiles © OpenStreetMap');
    expect([...credit.querySelectorAll('a')].map((a) => a.getAttribute('href'))).toEqual(
        expect.arrayContaining([
            'https://stadiamaps.com/attribution/',
            'https://openmaptiles.org/',
            'https://www.openstreetmap.org/copyright',
        ]),
    );
    // The next tile that loads clears it.
    fireEvent.load(tiles[tiles.length - 1]);
    await waitFor(() => expect(screen.queryByText('Map tiles unavailable')).toBeNull());
});

test('a focused pin is selected with Enter, like a button', async () => {
    serveResources([]);
    const onSelect = vi.fn();
    render(
        <QueueMap
            rows={[placed('a', 'Kurla')]}
            selectedId={null}
            heldIds={[]}
            onSelect={onSelect}
            onOpen={vi.fn()}
        />,
    );
    const [pin] = await pins();
    const marker = pin.closest<HTMLElement>('[tabindex="0"]')!;
    marker.focus();
    fireEvent.keyPress(marker, { key: 'Enter', code: 'Enter', keyCode: 13, charCode: 13 });
    expect(onSelect).toHaveBeenCalledWith('a');
});

// ----- Phase 9D -----

afterEach(() => {
    vi.restoreAllMocks();
});

const FAR = [
    resource({ id: 'r-n', provider_name: 'North Store', latitude: 19.3, longitude: 72.85 }),
    resource({ id: 'r-s', provider_name: 'South Store', latitude: 18.9, longitude: 72.82 }),
];
const marker = (pin: HTMLElement) => pin.closest<HTMLElement>('.leaflet-marker-icon')!;

test('requests sit above resources, larger; resources are small squares with an SVG glyph', async () => {
    serveResources(FAR);
    render(
        <QueueMap
            rows={[placed('a', 'Kurla', 19.07, 72.88)]}
            selectedId={null}
            heldIds={[]}
            onSelect={vi.fn()}
            onOpen={vi.fn()}
        />,
    );
    await waitFor(async () => expect(await pins()).toHaveLength(3));
    const [request, ...stores] = await pins();
    // Above every resource whatever its place on screen: a pane over the markers' (600)
    const pane = (pin: HTMLElement) => Number(marker(pin).parentElement!.style.zIndex || 600);
    for (const store of stores) {
        expect(pane(request)).toBeGreaterThan(pane(store));
        expect(marker(store).style.width).toBe('22px');
        const glyph = store.querySelector('svg')!;
        expect(glyph.namespaceURI).toBe('http://www.w3.org/2000/svg');
        expect(glyph).toHaveAttribute('aria-hidden', 'true');
        expect(store.textContent).toBe('');
    }
    expect(marker(request).style.width).toBe('36px');
    expect(screen.getByRole('list', { name: 'Legend' })).toHaveTextContent('A resource');
});

test('the map fits the request pins, not the resources; Fit to pins fits them again', async () => {
    const fitBounds = vi.spyOn(L.Map.prototype, 'fitBounds');
    serveResources(FAR);
    render(
        <QueueMap
            rows={[placed('a', 'Kurla', 19.07, 72.88), placed('b', 'Dadar', 19.02, 72.84)]}
            selectedId={null}
            heldIds={[]}
            onSelect={vi.fn()}
            onOpen={vi.fn()}
        />,
    );
    await waitFor(async () => expect(await pins()).toHaveLength(4));
    expect(fitBounds).toHaveBeenCalledTimes(1); // once, and not again when the resources came
    const [bounds, options] = fitBounds.mock.calls[0] as [L.LatLngBounds, L.FitBoundsOptions];
    expect(bounds.getSouth()).toBe(19.02);
    expect(bounds.getNorth()).toBe(19.07);
    // Room for the zoom control on the left, and for the attribution at the foot
    expect(options.paddingTopLeft).toEqual([64, 32]);
    expect(options.paddingBottomRight).toEqual([32, 40]);

    await userEvent.click(screen.getByRole('button', { name: 'Fit to pins' }));
    expect(fitBounds).toHaveBeenCalledTimes(2);
});

test('with an empty queue the map still draws the resources, fitted, and says so', async () => {
    const fitBounds = vi.spyOn(L.Map.prototype, 'fitBounds');
    serveResources(FAR);
    render(
        <QueueMap
            rows={[]}
            selectedId={null}
            heldIds={[]}
            onSelect={vi.fn()}
            onOpen={vi.fn()}
            empty="No open requests"
        />,
    );
    await waitFor(async () => expect(await pins()).toHaveLength(2));
    expect(screen.getByText('No open requests')).toBeInTheDocument();
    await waitFor(() => expect(fitBounds).toHaveBeenCalledTimes(1));
    const [bounds] = fitBounds.mock.calls[0] as [L.LatLngBounds];
    expect([bounds.getSouth(), bounds.getNorth()]).toEqual([18.9, 19.3]);
});

test('Show resources hides the resource pins and says so', async () => {
    serveResources(FAR);
    const onShowResources = vi.fn();
    const props = {
        rows: [placed('a', 'Kurla')],
        selectedId: null,
        heldIds: [],
        onSelect: vi.fn(),
        onOpen: vi.fn(),
        onShowResources,
    };
    const { rerender } = render(<QueueMap {...props} />);
    await waitFor(async () => expect(await pins()).toHaveLength(3));
    const toggle = screen.getByRole('checkbox', { name: 'Show resources' });
    expect(toggle).toBeChecked();
    await userEvent.click(toggle);
    expect(onShowResources).toHaveBeenCalledWith(false);
    rerender(<QueueMap {...props} showResources={false} />);
    await waitFor(async () => expect(await pins()).toHaveLength(1));
    expect(screen.getByRole('checkbox', { name: 'Show resources' })).not.toBeChecked();
    expect(screen.getByText('1 request shown; resources hidden.')).toBeInTheDocument();
});

test('requests at the same place share one pin with their count, and its card lists them', async () => {
    serveResources([]);
    const onSelect = vi.fn();
    const onOpen = vi.fn();
    const rows = [
        placed('a', 'Kurla Station', 19.0661, 72.879, 'U1 - Critical'),
        queueItem(
            { location: 'Kurla Station', latitude: 19.0661, longitude: 72.879, need_type: 'food' },
            { id: 'b', urgency_level: 'U3 - Medium', need_type: 'food' },
        ),
        placed('c', 'Dadar', 19.02, 72.84, 'U2 - High'),
    ];
    const { rerender } = render(
        <QueueMap rows={rows} selectedId={null} heldIds={[]} onSelect={onSelect} onOpen={onOpen} />,
    );
    await waitFor(async () => expect(await pins()).toHaveLength(2));
    const [both] = await pins();
    expect(both.textContent).toBe('2');
    expect(both).toHaveAccessibleName(
        '2 requests at Kurla Station: U1 Critical: Medical; U3 Medium: Food',
    );
    expect(both.className).toContain('map-pin-u1'); // the most urgent there
    fireEvent.click(both);
    expect(onSelect).toHaveBeenCalledWith('a');
    rerender(
        <QueueMap rows={rows} selectedId="a" heldIds={[]} onSelect={onSelect} onOpen={onOpen} />,
    );
    expect(screen.getByText(/2 requests at/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Open details: U3 Medium, Food' }));
    expect(onOpen).toHaveBeenCalledWith('b');
    expect(screen.getByRole('button', { name: 'Open details: U1 Critical, Medical' })).toHaveClass(
        'btn-secondary',
    );
    await userEvent.click(screen.getByRole('button', { name: 'Close the card' }));
    expect(onSelect).toHaveBeenLastCalledWith(null);
});

test('resource pins redraw in place when asked, without remounting the map', async () => {
    let units = 4;
    fakeApi((req: Sent) =>
        req.url.endsWith('/resources')
            ? { status: 200, data: [resource({ quantity_available: units })] }
            : { status: 200, data: {} },
    );
    const props = {
        rows: [placed('a', 'Kurla')],
        selectedId: null,
        heldIds: [],
        onSelect: vi.fn(),
        onOpen: vi.fn(),
    };
    const { rerender } = render(<QueueMap {...props} resourcesVersion={0} />);
    await screen.findByRole('img', { name: 'Resource: Sion Hospital, medical, 4 units' });
    const container = screen.getByTestId('leaflet-map');
    units = 1;
    rerender(<QueueMap {...props} resourcesVersion={1} />);
    await screen.findByRole('img', { name: 'Resource: Sion Hospital, medical, 1 units' });
    expect(screen.getByTestId('leaflet-map')).toBe(container);
});

test('a fulfilled request maps the resources it was sent from, labelled "Sent from"', async () => {
    serveResources(RESOURCES);
    const request = crisisRequest({
        status: 'fulfilled',
        extraction: { need_type: 'medical', location: 'Bandra', latitude: 19.05, longitude: 72.84 },
    });
    const sent = (id: string, units: number) => ({
        dispatch_id: `d-${id}-${units}`,
        dispatched_at: '2026-12-11T10:00:00Z',
        quantity_dispatched: units,
        resource_id: id,
        resource_provider: 'x',
    });
    render(
        <SentFromMap
            request={request}
            dispatches={[sent(RESOURCES[0].id, 2), sent(RESOURCES[0].id, 1), sent('r-2', 3)]}
        />,
    );
    await waitFor(async () => expect(await pins()).toHaveLength(3));
    expect((await pins()).map((p) => p.getAttribute('aria-label')).slice(1)).toEqual([
        'Sent from: Sion Hospital, 3 units',
        'Sent from: Second Hospital, 3 units',
    ]);
    expect(document.querySelectorAll('path.map-line')).toHaveLength(2);
    expect(screen.getByText(/^Sent from:/)).toBeInTheDocument();
});
