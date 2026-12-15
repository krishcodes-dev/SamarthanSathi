// The maps, with the real Leaflet: jsdom lays nothing out, so the containers get a size here.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, beforeAll, expect, test, vi } from 'vitest';
import { fakeApi, type Sent } from '../test/fakeApi';
import { asRequest, match, queueItem, resource } from '../test/data';
import MatchesMap from './MatchesMap';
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
const pins = () => screen.findAllByRole('img', { name: /./ });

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

test('if the tiles fail, the pins stay and the map says so', async () => {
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
    const tile = document.querySelector<HTMLImageElement>('img.leaflet-tile');
    expect(tile).not.toBeNull();
    expect(tile!.src).toMatch(/^https:\/\/tiles\.stadiamaps\.com\/tiles\/alidade_smooth_dark\//);
    expect(tile!.referrerPolicy).toBe('strict-origin'); // set as a property by Leaflet
    fireEvent.error(tile!);
    expect(await screen.findByText('Map tiles unavailable')).toBeInTheDocument();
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
