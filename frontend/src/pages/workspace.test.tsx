// The dispatcher workspace (Phase 9C): the held feedback form, and the selection and focus rules.
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import type { QueueItem } from '../api/client';
import useStore, { JUST_IN_MS } from '../store/useStore';
import { fakeApi as fakeServer, type Reply, type Sent } from '../test/fakeApi';
import { fakeStream } from '../test/fakeStream';
import {
    dispatched,
    leaveAndReturn,
    match,
    matches,
    queueItem,
    REQUEST_ID,
    signInAs,
    withRequestPages,
} from '../test/data';
import { setWidth } from '../test/media';
import { LIVE_REFETCH_MS, LIVE_RETRY_BASE_MS } from '../utils/useLiveEvents';
import Dashboard from './Dashboard';
import RequestDetail from './RequestDetail';
import { crisisRequest } from '../test/data';

// The request panel loads the open request by id: the fake server answers that from its queue.
const fakeApi = (reply: (sent: Sent) => Reply | Promise<Reply>) =>
    fakeServer(withRequestPages(reply));

const OTHER_ID = '44444444-4444-4444-4444-444444444444';
const NEW_IDS = ['55555555-5555-5555-5555-555555555555', '66666666-6666-6666-6666-666666666666'];
const COMMENT = 'The road by the station was blocked; we went round by the flyover.';

const event = (kind: string, id: string) => `data: ${JSON.stringify({ kind, id })}\n\n`;

beforeEach(() => {
    useStore.setState({
        requests: [],
        resourceMatches: {},
        backendStatus: 'checking',
        held: [],
        drafts: {},
        queueLoadedAt: null,
        arrivals: 0,
        arrivedAt: {},
    });
    vi.spyOn(Math, 'random').mockReturnValue(0); // reconnects after exactly LIVE_RETRY_BASE_MS
    setWidth(1440);
});
afterEach(() => {
    vi.useRealTimers();
});

/** Where the router is: the workspace keeps its selection, filters and view in the URL. */
function Location() {
    const { pathname, search } = useLocation();
    return <output data-testid="location">{pathname + search}</output>;
}

function renderWorkspace(path = '/dashboard') {
    signInAs('dispatcher');
    render(
        <MemoryRouter initialEntries={[path]}>
            <Routes>
                <Route path="/dashboard" element={<Dashboard />} />
                <Route path="/requests/:id" element={<p>Request page</p>} />
            </Routes>
            <Location />
        </MemoryRouter>,
    );
}
const location = () => screen.getByTestId('location').textContent;

/** Let the live refetch's throttle window pass, so the next event refetches at once. */
const pastThrottle = () => act(() => vi.advanceTimersByTimeAsync(LIVE_REFETCH_MS * 2));

// ----- the rule this phase must not break -----

/** Open the request, then its matches, and dispatch the whole need: the feedback form opens. */
async function dispatchTheWholeNeed() {
    const queue = await screen.findByRole('list', { name: /Open requests/ });
    await userEvent.click(within(queue).getByRole('button', { name: /Medical/ }));
    await userEvent.click(await screen.findByRole('button', { name: /^Dispatch$/ }));
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    return screen.findByLabelText('Comment');
}

test('the held feedback form keeps what was typed through fulfilment, removal, refetches and a reconnect', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let phase: 'open' | 'fulfilled' | 'removed' = 'open';
    const sent = fakeApi((req: Sent) => {
        if (req.url.endsWith('/health')) return { status: 200, data: {} };
        if (req.url.endsWith('/queue')) {
            const item = queueItem({ quantity: 3 });
            if (phase === 'open') return { status: 200, data: [item] };
            if (phase === 'fulfilled')
                return {
                    status: 200,
                    data: [{ ...item, status: 'fulfilled', fulfilled_quantity: 3 }],
                };
            return { status: 200, data: [] }; // it has left the queue
        }
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([match(5)], 3) };
        if (req.url.includes('/dispatch/')) {
            phase = 'fulfilled';
            return { status: 201, data: dispatched(3, 'fulfilled') };
        }
        return { status: 200, data: {} };
    });
    const streams = fakeStream();
    renderWorkspace();
    await waitFor(() => expect(streams).toHaveLength(1));

    const comment = await dispatchTheWholeNeed();
    await userEvent.type(comment, COMMENT);
    await userEvent.click(screen.getByRole('button', { name: 'Resource matching: 4 of 5' }));
    const queueCalls = () => sent.filter((s) => s.url.endsWith('/queue')).length;

    // Another dispatcher's event: the request is fulfilled.
    await pastThrottle();
    let before = queueCalls();
    act(() => streams[0].send(event('request_changed', REQUEST_ID)));
    await waitFor(() => expect(queueCalls()).toBe(before + 1));

    // It leaves the queue.
    phase = 'removed';
    await pastThrottle();
    before = queueCalls();
    act(() => streams[0].send(event('request_changed', REQUEST_ID)));
    await waitFor(() => expect(queueCalls()).toBe(before + 1));

    // A refetch on coming back to the tab, and a reconnect (which refetches too).
    await pastThrottle();
    before = queueCalls();
    act(() => leaveAndReturn());
    await waitFor(() => expect(queueCalls()).toBeGreaterThan(before));
    await waitFor(() => expect(streams.length).toBeGreaterThan(1));
    const live = streams[streams.length - 1];
    await pastThrottle();
    before = queueCalls();
    act(() => live.end());
    await act(() => vi.advanceTimersByTimeAsync(LIVE_RETRY_BASE_MS + 50));
    await waitFor(() => expect(queueCalls()).toBeGreaterThan(before));

    expect(screen.getByLabelText('Comment')).toHaveValue(COMMENT);
    expect(screen.getByRole('button', { name: 'Resource matching: 4 of 5' })).toHaveAttribute(
        'aria-pressed',
        'true',
    );
    expect(screen.getByRole('button', { name: 'Submit feedback' })).toBeEnabled();
});

// ----- selection and focus (step 2: the queue and the detail side by side) -----

const rows = (): QueueItem[] => [
    queueItem({ quantity: 3 }),
    queueItem(
        { need_type: 'water', location: 'Kurla' },
        {
            id: OTHER_ID,
            reference_code: 'WWWW-2222',
            need_type: 'water',
            urgency_level: 'U3 - Medium',
            raw_text: 'Water needed in Kurla',
        },
    ),
];
const arrivals = (): QueueItem[] =>
    NEW_IDS.map((id, i) =>
        queueItem(
            { need_type: 'shelter', location: `Dadar ${i}` },
            { id, reference_code: `NEW${i}-AAAA`, need_type: 'shelter', raw_text: `New ${i}` },
        ),
    );

/** The queue answers `current()`; matches, detail and the rest answer something harmless. */
function serve(current: () => QueueItem[]) {
    return fakeApi((req: Sent) => {
        if (req.url.endsWith('/health')) return { status: 200, data: {} };
        if (req.url.endsWith('/queue')) return { status: 200, data: current() };
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([], 3) };
        if (/\/(dispatches|events|messages)$/.test(req.url)) return { status: 200, data: [] };
        return { status: 200, data: {} };
    });
}

const queueList = () => screen.findByRole('list', { name: /Open requests/ });
const row = async (name: RegExp) =>
    within(await queueList()).findByRole('button', { name, hidden: false });

test('selecting a row puts it in the URL and marks it by more than colour', async () => {
    serve(rows);
    renderWorkspace();
    const water = await row(/Water/);
    await userEvent.click(water);
    expect(location()).toBe(`/dashboard?request=${OTHER_ID}`);
    expect(water).toHaveAttribute('aria-current', 'true');
    expect(within(water).getByText('Selected')).toBeInTheDocument();
});

test('a refresh keeps the selection, the focus and the URL, and announces new requests once', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let queue = rows();
    serve(() => queue);
    const streams = fakeStream();
    renderWorkspace(`/dashboard?request=${OTHER_ID}`);
    await waitFor(() => expect(streams).toHaveLength(1));
    const water = await row(/Water/);
    water.focus();

    queue = [...arrivals(), ...rows()]; // two new requests, ranked above
    await pastThrottle();
    act(() => {
        for (const id of NEW_IDS) streams[0].send(event('request_created', id));
    });
    await screen.findByRole('button', { name: /Shelter.*Dadar 0/ });
    // The first event loaded both: one announcement for the batch.
    const announcer = screen.getByTestId('queue-announcer');
    expect(announcer).toHaveAttribute('role', 'status');
    expect(announcer).toHaveTextContent(/^2 new requests$/);
    await pastThrottle(); // the rest of the burst: one more load, nothing new in it
    expect(announcer).toHaveTextContent(/^$/);

    expect(water).toHaveFocus();
    expect(water).toHaveAttribute('aria-current', 'true');
    expect(location()).toBe(`/dashboard?request=${OTHER_ID}`);
});

test('arrow keys move between rows; Enter opens one', async () => {
    serve(rows);
    renderWorkspace();
    const medical = await row(/Medical/);
    medical.focus();
    await userEvent.keyboard('{ArrowDown}');
    expect(await row(/Water/)).toHaveFocus();
    await userEvent.keyboard('{ArrowUp}');
    expect(medical).toHaveFocus();
    await userEvent.keyboard('{Enter}');
    expect(location()).toBe(`/dashboard?request=${REQUEST_ID}`);
});

test('filters, view and selection come back from the URL, labelled as over this list', async () => {
    serve(rows);
    renderWorkspace(`/dashboard?status=new&urgency=U3&request=${OTHER_ID}`);
    expect(await screen.findByLabelText('Status, in this list')).toHaveValue('new');
    expect(screen.getByLabelText('Urgency, in this list')).toHaveValue('U3');
    expect(await row(/Water/)).toHaveAttribute('aria-current', 'true');
    expect(within(await queueList()).queryByRole('button', { name: /Medical/ })).toBeNull();
    expect(screen.getByText('Showing 1 of 2 requests in this list')).toBeInTheDocument();
});

test('below 768 px a row opens the request page', async () => {
    setWidth(390);
    serve(rows);
    renderWorkspace();
    await userEvent.click(await row(/Water/));
    expect(location()).toBe(`/requests/${OTHER_ID}`);
});

// ----- the detail pane (step 3) -----

test('the reasons show without their emoji, and the scores sit behind one disclosure', async () => {
    const reasoned = queueItem(
        { quantity: 3 },
        {
            urgency_analysis: {
                score: 90,
                level: 'U1 - Critical',
                confidence: 1,
                reasoning: [
                    '🎯 Final urgency score: 90/100',
                    "⚠️ Life-threatening keyword: 'rising' (+70)",
                ],
            },
        },
    );
    const ranked = {
        ...match(5),
        match_score: 0.8,
        reasoning: ['📍 Distance: 5.0km (Score: 74, Weight: 80%)'],
    };
    const other = { ...match(9), resource_id: 'second', provider_name: 'Second Hospital' };
    fakeApi((req: Sent) => {
        if (req.url.endsWith('/health')) return { status: 200, data: {} };
        if (req.url.endsWith('/queue')) return { status: 200, data: [reasoned] };
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([ranked, other], 3) };
        return { status: 200, data: {} };
    });
    renderWorkspace(`/dashboard?request=${REQUEST_ID}`);
    const pane = within(await screen.findByRole('region', { name: /^Request / }));
    const why = within(await pane.findByRole('region', { name: 'Why this urgency' }));
    expect(why.getAllByRole('listitem').map((li) => li.textContent)).toEqual([
        'Final urgency score: 90/100',
        "Life-threatening keyword: 'rising' (+70)",
    ]);

    // Numbered as on the map: 1, 2.
    const ranking = within(await pane.findByRole('list', { name: 'Ranked resources' }));
    const [first, second] = ranking.getAllByRole('listitem');
    expect(first).toHaveTextContent(/^1Rank 1: Lilavati Hospital/);
    expect(second).toHaveTextContent(/^2Rank 2: Second Hospital/);

    // One disclosure, and the match score called what it is.
    const disclosures = screen
        .getByRole('region', { name: /^Request / })
        .querySelectorAll('details');
    expect(disclosures).toHaveLength(1);
    const scored = within(disclosures[0]);
    expect(scored.getByText(/It is not a probability/)).toBeInTheDocument();
    expect(scored.getByText(/Lilavati Hospital: ranking score/)).toHaveTextContent('0.80');
    expect(scored.getByText('Distance: 5.0km (Score: 74, Weight: 80%)')).toBeInTheDocument();
    expect(screen.queryByText(/% match/)).toBeNull();
    expect(document.body).not.toHaveTextContent(/[🎯⚠📍]/u);
});

test('the feedback form keeps its answers through opening another request and coming back', async () => {
    let fulfilled = false;
    fakeApi((req: Sent) => {
        if (req.url.endsWith('/health')) return { status: 200, data: {} };
        if (req.url.endsWith('/queue')) return { status: 200, data: rows() };
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([match(5)], 3) };
        if (req.url.includes('/dispatch/')) {
            fulfilled = true;
            return { status: 201, data: dispatched(3, 'fulfilled') };
        }
        return { status: 200, data: {} };
    });
    renderWorkspace(`/dashboard?request=${REQUEST_ID}`);
    await userEvent.click(await screen.findByRole('button', { name: /^Dispatch$/ }));
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    await userEvent.type(await screen.findByLabelText('Comment'), COMMENT);
    expect(fulfilled).toBe(true);

    await userEvent.click(await row(/Water/)); // another request: the form isn't shown
    await waitFor(() => expect(screen.queryByLabelText('Comment')).toBeNull());
    await userEvent.click(await row(/Medical/)); // back: it is, with what was typed
    expect(await screen.findByLabelText('Comment')).toHaveValue(COMMENT);
});

// ----- dispatch (step 4) -----

test('a 409 in the pane refetches the stock and the need; nothing changes before the server says so', async () => {
    let stock = 5;
    let refuse = true;
    const sent = fakeApi((req: Sent) => {
        if (req.url.endsWith('/health')) return { status: 200, data: {} };
        if (req.url.endsWith('/queue')) return { status: 200, data: rows() };
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([match(stock)], 3) };
        if (req.url.includes('/dispatch/')) {
            if (refuse) {
                refuse = false;
                stock = 1; // someone else took 4 meanwhile
                return { status: 409, data: { detail: 'Not enough stock' } };
            }
            return { status: 201, data: dispatched(1) };
        }
        return { status: 200, data: {} };
    });
    renderWorkspace(`/dashboard?request=${REQUEST_ID}`);
    expect(await screen.findByText('5 units available')).toBeInTheDocument();
    const calls = (end: string) => sent.filter((s) => s.url.endsWith(end)).length;
    const matchesBefore = calls('/matches');
    const requestBefore = calls(`/requests/${REQUEST_ID}`);

    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/Not enough stock/);
    await waitFor(() => expect(calls('/matches')).toBe(matchesBefore + 1));
    expect(calls(`/requests/${REQUEST_ID}`)).toBe(requestBefore + 1);
    // The new stock, from the server; the form asks again with it.
    expect(await screen.findByText('1 units available')).toBeInTheDocument();
    expect(screen.getByRole('spinbutton')).toHaveValue(1);
});

test('a dispatch shows the stock the server reports, not a guess', async () => {
    fakeApi((req: Sent) => {
        if (req.url.endsWith('/health')) return { status: 200, data: {} };
        if (req.url.endsWith('/queue')) return { status: 200, data: rows() };
        // The server still reports 5 (another delivery came in meanwhile): so does the page.
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([match(5)], 3) };
        if (req.url.includes('/dispatch/')) return { status: 201, data: dispatched(2) };
        return { status: 200, data: {} };
    });
    renderWorkspace(`/dashboard?request=${REQUEST_ID}`);
    await userEvent.click(await screen.findByRole('button', { name: /^Dispatch$/ }));
    await userEvent.clear(screen.getByRole('spinbutton'));
    await userEvent.type(screen.getByRole('spinbutton'), '2');
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    await screen.findByLabelText('Comment'); // dispatched: the feedback form opens
    expect(screen.getByText('5 units available')).toBeInTheDocument();
    expect(screen.queryByText('3 units available')).toBeNull();
});

// ----- the map (step 5) -----

test('the map view is a toggle kept in the URL, and keeps the filters', async () => {
    fakeApi((req: Sent) => {
        if (req.url.endsWith('/health')) return { status: 200, data: {} };
        if (req.url.endsWith('/queue')) return { status: 200, data: rows() };
        if (req.url.endsWith('/resources')) return { status: 200, data: [] };
        return { status: 200, data: {} };
    });
    renderWorkspace('/dashboard?urgency=U1');
    const map = await screen.findByRole('button', { name: 'Map' });
    expect(map).toHaveAttribute('aria-pressed', 'false');
    await userEvent.click(map);
    expect(location()).toBe('/dashboard?urgency=U1&view=map');
    expect(screen.getByRole('button', { name: 'Map' })).toHaveAttribute('aria-pressed', 'true');
    expect(await screen.findByRole('region', { name: 'Map of the queue' })).toBeInTheDocument();
    // From 1280 px the list stays, beside the map (9D); below, the map takes its place.
    expect(screen.getByRole('list', { name: 'Open requests' })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'List' }));
    expect(location()).toBe('/dashboard?urgency=U1');
    expect(await screen.findByRole('list', { name: 'Open requests' })).toBeInTheDocument();
});

// ----- Phase 9D: the compact workspace -----

test('the filters name themselves: "All statuses", "All urgencies"; their labels are for screen readers', async () => {
    serve(rows);
    renderWorkspace();
    for (const [name, all] of [
        ['Status, in this list', 'All statuses'],
        ['Urgency, in this list', 'All urgencies'],
    ]) {
        const select = await screen.findByRole('combobox', { name });
        expect(document.querySelector(`label[for="${select.id}"]`)).toHaveClass('sr-only');
        const options = within(select).getAllByRole('option');
        expect(options[0]).toHaveTextContent(new RegExp(`^${all}$`)); // the caption gives the count
        expect(options.slice(1).every((o) => /\(\d+\)$/.test(o.textContent ?? ''))).toBe(true);
    }
    expect(screen.getByText('Showing 2 of 2 requests in this list')).toBeInTheDocument();
    // The toggle is the neutral kind: the one teal button belongs to the overview.
    expect(screen.getByRole('button', { name: 'List' })).not.toHaveClass('btn-primary');
});

test('with nothing selected, the pane gives an overview of this list and never selects', async () => {
    serve(rows);
    renderWorkspace();
    const overview = await screen.findByRole('region', { name: 'In this list' });
    const counts = within(overview).getByRole('list', {
        name: 'Requests by urgency, in this list',
    });
    const count = (label: RegExp) =>
        within(counts).getByText(label).closest('li')!.textContent!.replace(/\D+/g, '');
    expect(count(/U1 Critical/)).toBe('11'); // "U1" and its count, 1
    expect(count(/U3 Medium/)).toBe('31');
    expect(count(/U2 High/)).toBe('20');
    expect(within(overview).getByText(/Oldest open request/)).toBeInTheDocument();
    // Nothing selected by itself
    expect(location()).toBe('/dashboard');
    expect(document.querySelector('[aria-current="true"]')).toBeNull();
    await userEvent.click(within(overview).getByRole('button', { name: 'Open the most urgent' }));
    expect(location()).toBe(`/dashboard?request=${REQUEST_ID}`);
});

test('a row: the sent count on line 1, a long place cut with its full text kept, a bar only once sent', async () => {
    const long = 'Andheri Station (W), Swami Vivekanand Road, Gaondevi Dongri, Andheri West';
    serve(() => [
        queueItem({ quantity: 3, location: long }),
        queueItem(
            { need_type: 'water', quantity: 4 },
            { id: OTHER_ID, need_type: 'water', fulfilled_quantity: 1, remaining_quantity: 3 },
        ),
    ]);
    renderWorkspace();
    const medical = await row(/Medical/);
    expect(medical).toHaveAccessibleName(expect.stringContaining(long));
    expect(within(medical).getByTitle(long)).toHaveClass('truncate');
    expect(within(medical).getByText('0 of 3 sent')).toBeInTheDocument();
    expect(medical.querySelector('.h-1')).toBeNull(); // nothing sent: no bar
    expect((await row(/Water/)).querySelector('.h-1')).not.toBeNull();
});

test('the pane says what is still needed until something is sent, then how much was', async () => {
    serve(() => [queueItem({ quantity: 3 })]);
    renderWorkspace(`/dashboard?request=${REQUEST_ID}`);
    const summary = await screen.findByRole('region', { name: 'Summary' });
    expect(within(summary).getByText('3 still needed')).toBeInTheDocument();
    expect(within(summary).queryByText(/of 3 sent/)).toBeNull();
});

test('find by code is a compact search: a placeholder that reads as one, and Enter', async () => {
    serve(rows);
    renderWorkspace();
    const field = await screen.findByRole('searchbox', { name: 'Find by code' });
    expect(field).toHaveAttribute('placeholder', 'e.g. K7M2-9QXA');
    expect(field).toHaveClass('placeholder:normal-case');
    expect(screen.queryByRole('button', { name: 'Find' })).toBeNull();
    // Refresh is a quiet icon button with a name, next to the time of the last load
    expect(screen.getByRole('button', { name: 'Refresh the queue' })).toHaveClass('btn-ghost');
    expect(await screen.findByText(/^Updated \d\d:\d\d$/)).toBeInTheDocument();
});

test('the API state and the live state sit together, once, in the page bar', async () => {
    serve(rows);
    renderWorkspace();
    const bar = (await screen.findByText('Online')).closest('div')!;
    expect(within(bar).getByRole('status')).toBeInTheDocument(); // LiveStatus beside it
    expect(within(screen.getByRole('banner')).queryByRole('status')).toBeNull();
});

// ----- Phase 9D: the map beside the list, and "Just in" -----

const onMap = (id: string, location: string, lat: number, lng: number) =>
    queueItem({ location, latitude: lat, longitude: lng }, { id });

/** The queue answers `current()`, the resources `stores()`; the rest as serve() does. */
function serveMap(current: () => QueueItem[], stores: () => unknown[] = () => []) {
    return fakeApi((req: Sent) => {
        if (req.url.endsWith('/health')) return { status: 200, data: {} };
        if (req.url.endsWith('/queue')) return { status: 200, data: current() };
        if (req.url.endsWith('/resources')) return { status: 200, data: stores() };
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([], 3) };
        if (/\/(dispatches|events|messages)$/.test(req.url)) return { status: 200, data: [] };
        return { status: 200, data: {} };
    });
}

test('from 1280 px the map takes the pane: a row shows its card, Open details opens the request', async () => {
    serveMap(() => [onMap(REQUEST_ID, 'Kurla', 19.07, 72.88)]);
    renderWorkspace('/dashboard?view=map');
    const region = await screen.findByRole('region', { name: 'Map of the queue' });
    await userEvent.click(await row(/Medical/));
    expect(location()).toBe('/dashboard?view=map'); // only chosen, not opened
    expect(await row(/Medical/)).toHaveAttribute('aria-current', 'true');
    await userEvent.click(within(region).getByRole('button', { name: 'Open details' }));
    expect(location()).toBe(`/dashboard?view=map&request=${REQUEST_ID}`);
    expect(screen.queryByRole('region', { name: 'Map of the queue' })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: /Back to the map/ }));
    expect(await screen.findByRole('region', { name: 'Map of the queue' })).toBeInTheDocument();
});

test('the map view draws with an empty queue', async () => {
    serveMap(() => []);
    renderWorkspace('/dashboard?view=map');
    const region = await screen.findByRole('region', { name: 'Map of the queue' });
    expect(within(region).getByText('No open requests')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Map' })).toHaveAttribute('aria-pressed', 'true');
});

test('Show resources is kept in the URL', async () => {
    serveMap(() => rows());
    renderWorkspace('/dashboard?view=map');
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Show resources' }));
    expect(location()).toBe('/dashboard?view=map&resources=hide');
    expect(screen.getByRole('checkbox', { name: 'Show resources' })).not.toBeChecked();
    await userEvent.click(screen.getByRole('checkbox', { name: 'Show resources' }));
    expect(location()).toBe('/dashboard?view=map');
});

test('a resource_changed event refetches the map’s resources, without remounting it', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const sent = serveMap(() => rows());
    const streams = fakeStream();
    renderWorkspace('/dashboard?view=map');
    await waitFor(() => expect(streams).toHaveLength(1));
    const map = await screen.findByTestId('leaflet-map');
    await pastThrottle();
    const before = sent.filter((r) => r.url.endsWith('/resources')).length;
    act(() => streams[0].send(event('resource_changed', 'r-1')));
    await waitFor(() =>
        expect(sent.filter((r) => r.url.endsWith('/resources')).length).toBeGreaterThan(before),
    );
    expect(screen.getByTestId('leaflet-map')).toBe(map);
});

test('rows that arrive after the load say "Just in" for a minute, then not', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let queue = rows();
    serve(() => queue);
    const streams = fakeStream();
    renderWorkspace();
    await waitFor(() => expect(streams).toHaveLength(1));
    expect(within(await row(/Water/)).queryByText('Just in')).toBeNull(); // the first load: none

    queue = [...arrivals(), ...rows()];
    await pastThrottle();
    act(() => streams[0].send(event('request_created', NEW_IDS[0])));
    const fresh = await row(/Shelter.*Dadar 0/);
    expect(within(fresh).getByText('Just in')).toHaveClass('just-in');
    expect(within(await row(/Water/)).queryByText('Just in')).toBeNull();
    expect(screen.getByTestId('queue-announcer')).toHaveTextContent('2 new requests');

    await act(() => vi.advanceTimersByTimeAsync(JUST_IN_MS - 5_000));
    expect(within(await row(/Shelter.*Dadar 0/)).getByText('Just in')).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(within(await row(/Shelter.*Dadar 0/)).queryByText('Just in')).toBeNull();
});

// ----- find by code -----

function findByCodeServer() {
    return fakeApi((req: Sent) => {
        const path = req.url.replace(/^.*\/api\/v1/, '');
        if (path.startsWith('/requests/by-code/')) return { status: 200, data: crisisRequest() };
        if (req.method === 'GET' && path === `/requests/${REQUEST_ID}`)
            return { status: 200, data: crisisRequest() };
        return { status: 200, data: [] };
    });
}
function renderWithRealRequestPage() {
    signInAs('dispatcher');
    render(
        <MemoryRouter initialEntries={['/dashboard']}>
            <Routes>
                <Route path="/dashboard" element={<Dashboard />} />
                <Route path="/requests/:id" element={<RequestDetail />} />
            </Routes>
            <Location />
        </MemoryRouter>,
    );
}

test('find by code at 1280 px and up opens the request in the pane, focus on its heading', async () => {
    findByCodeServer();
    renderWithRealRequestPage();
    await userEvent.type(await screen.findByLabelText('Find by code'), 'k7m2-9qxa{Enter}');
    await waitFor(() => expect(location()).toBe(`/dashboard?request=${REQUEST_ID}`));
    const heading = await screen.findByRole('heading', { level: 2, name: /^Request/ });
    await waitFor(() => expect(document.activeElement).toBe(heading));
});

test('find by code below 1280 px opens the request page, focus on its heading', async () => {
    setWidth(1024);
    findByCodeServer();
    renderWithRealRequestPage();
    await userEvent.type(await screen.findByLabelText('Find by code'), 'k7m2-9qxa{Enter}');
    await waitFor(() => expect(location()).toBe(`/requests/${REQUEST_ID}`));
    const heading = await screen.findByRole('heading', { level: 1, name: 'Food request' });
    await waitFor(() => expect(document.activeElement).toBe(heading));
});
