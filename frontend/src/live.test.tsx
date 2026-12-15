import { act, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, test, vi } from 'vitest';
import { AppRoutes } from './App';
import LiveStatus from './components/LiveStatus';
import { LIVE_STATUS_GRACE_MS } from './utils/useLiveHealth';
import type { LiveEvent } from './api/sse';
import useStore from './store/useStore';
import { fakeApi, type Sent } from './test/fakeApi';
import { fakeStream } from './test/fakeStream';
import { REQUEST_ID, RESOURCE_ID, crisisRequest, resource, session, signInAs } from './test/data';
import throttle from './utils/throttle';
import useLiveEvents, {
    LIVE_REFETCH_MS,
    LIVE_RETRY_BASE_MS,
    LIVE_RETRY_JITTER,
    LIVE_RETRY_MAX_MS,
    retryDelay,
    useLiveState,
} from './utils/useLiveEvents';

let visibility: DocumentVisibilityState = 'visible';
Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility });
function setVisible(visible: boolean) {
    visibility = visible ? 'visible' : 'hidden';
    act(() => {
        document.dispatchEvent(new Event('visibilitychange'));
    });
}

afterEach(() => {
    visibility = 'visible';
    vi.useRealTimers();
});

const event = (kind: LiveEvent['kind'], id: string) => `data: ${JSON.stringify({ kind, id })}\n\n`;

function Listener({ onEvent, onOpen }: { onEvent: (e: LiveEvent) => void; onOpen?: () => void }) {
    useLiveEvents(onEvent, onOpen);
    return null;
}

// ----- backoff -----

test('the backoff doubles from the base up to the cap, with jitter of at most half', () => {
    expect(retryDelay(0, () => 0)).toBe(LIVE_RETRY_BASE_MS);
    expect(retryDelay(3, () => 0)).toBe(LIVE_RETRY_BASE_MS * 8);
    expect(retryDelay(30, () => 0)).toBe(LIVE_RETRY_MAX_MS);
    expect(retryDelay(30, () => 1)).toBe(LIVE_RETRY_MAX_MS * (1 - LIVE_RETRY_JITTER));
    expect(LIVE_RETRY_JITTER).toBe(0.5);
});

// ----- the connection -----

test('it opens the stream with the token in the header, never the URL, and passes events on', async () => {
    const streams = fakeStream();
    signInAs('dispatcher');
    const seen: LiveEvent[] = [];
    render(<Listener onEvent={(e) => seen.push(e)} />);
    await waitFor(() => expect(streams).toHaveLength(1));
    expect(streams[0].auth).toBe('Bearer token-dispatcher');
    expect(streams[0].url).toMatch(/\/stream$/);
    expect(streams[0].url).not.toContain('token');

    act(() => streams[0].send(': connected\n\n' + event('request_created', 'r1')));
    await waitFor(() => expect(seen).toEqual([{ kind: 'request_created', id: 'r1' }]));
});

test('signed out, it opens nothing', async () => {
    const streams = fakeStream();
    render(<Listener onEvent={() => {}} />);
    await new Promise((r) => setTimeout(r, 20));
    expect(streams).toHaveLength(0);
});

test('a hidden tab closes the stream; visible again, it opens a new one', async () => {
    const streams = fakeStream();
    signInAs('dispatcher');
    render(<Listener onEvent={() => {}} />);
    await waitFor(() => expect(streams).toHaveLength(1));

    setVisible(false);
    expect(streams[0].aborted()).toBe(true);
    await new Promise((r) => setTimeout(r, 20));
    expect(streams).toHaveLength(1); // nothing reopens while hidden

    setVisible(true);
    await waitFor(() => expect(streams).toHaveLength(2));
    expect(streams[1].aborted()).toBe(false);
});

test('unmounting closes the stream', async () => {
    const streams = fakeStream();
    signInAs('dispatcher');
    const { unmount } = render(<Listener onEvent={() => {}} />);
    await waitFor(() => expect(streams).toHaveLength(1));
    unmount();
    expect(streams[0].aborted()).toBe(true);
});

test('after drops it reconnects with growing waits, and a good stream resets them', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(Math, 'random').mockReturnValue(0); // no jitter: the full wait
    // Refused twice (the server waking), then open.
    const streams = fakeStream((n) => (n < 2 ? 503 : 200));
    signInAs('dispatcher');
    render(<Listener onEvent={() => {}} />);
    await waitFor(() => expect(streams).toHaveLength(1));

    await act(() => vi.advanceTimersByTimeAsync(LIVE_RETRY_BASE_MS - 50));
    expect(streams).toHaveLength(1); // still waiting out the first backoff
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(streams).toHaveLength(2);
    await act(() => vi.advanceTimersByTimeAsync(2 * LIVE_RETRY_BASE_MS - 150));
    expect(streams).toHaveLength(2); // the second wait is twice as long
    await act(() => vi.advanceTimersByTimeAsync(200));
    expect(streams).toHaveLength(3); // open now

    act(() => streams[2].end()); // the server ends it (the token expired)
    await act(() => vi.advanceTimersByTimeAsync(LIVE_RETRY_BASE_MS + 50));
    expect(streams).toHaveLength(4); // back to the base wait
});

test('a 401 refreshes the session once and reconnects with the new token', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let refreshes = 0;
    fakeApi((s: Sent) => {
        if (s.url.endsWith('/auth/refresh')) {
            refreshes += 1;
            return { status: 200, data: session('dispatcher', 'token-new') };
        }
        return { status: 200, data: [] };
    });
    const streams = fakeStream((n) => (n === 0 ? 401 : 200));
    signInAs('dispatcher');
    render(<Listener onEvent={() => {}} />);
    await waitFor(() => expect(refreshes).toBe(1));
    await act(() => vi.advanceTimersByTimeAsync(LIVE_RETRY_MAX_MS));
    expect(streams).toHaveLength(2);
    expect(streams[1].auth).toBe('Bearer token-new');
});

test('when the refresh fails too, it stops: no reconnects for a signed-out page', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fakeApi(() => ({ status: 401, data: { detail: 'Not signed in' } }));
    const streams = fakeStream(() => 401);
    signInAs('dispatcher');
    render(<Listener onEvent={() => {}} />);
    await waitFor(() => expect(streams).toHaveLength(1));
    await act(() => vi.advanceTimersByTimeAsync(LIVE_RETRY_MAX_MS * 2));
    expect(streams).toHaveLength(1);
});

// ----- a refetch whenever a stream opens (events sent while none was open are lost) -----

test('every stream that opens calls onOpen: the first, and each after a reconnect', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(Math, 'random').mockReturnValue(0);
    // Open, then (after the token-expiry end) refused once, then open again.
    const streams = fakeStream((n) => (n === 1 ? 503 : 200));
    signInAs('dispatcher');
    let opens = 0;
    render(<Listener onEvent={() => {}} onOpen={() => (opens += 1)} />);
    await waitFor(() => expect(opens).toBe(1)); // the first open

    act(() => streams[0].end()); // the token expired: the server ends the stream
    await act(() => vi.advanceTimersByTimeAsync(LIVE_RETRY_BASE_MS + 50));
    expect(streams).toHaveLength(2);
    expect(opens).toBe(1); // a refused attempt opened nothing
    await act(() => vi.advanceTimersByTimeAsync(2 * LIVE_RETRY_BASE_MS + 50));
    expect(streams).toHaveLength(3);
    expect(opens).toBe(2); // open again: once more
});

test('the dashboard refetches the queue when its stream reopens after the token expiry', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(Math, 'random').mockReturnValue(0);
    useStore.setState({ requests: [], backendStatus: 'checking', held: [], drafts: {} });
    const sent = fakeApi((s) => {
        if (s.url.endsWith('/auth/refresh')) return { status: 200, data: session('dispatcher') };
        if (s.url.endsWith('/health')) return { status: 200, data: { status: 'healthy' } };
        return { status: 200, data: [] };
    });
    const queueCalls = () => sent.filter((s) => s.url.includes('/requests/queue')).length;
    const streams = fakeStream();
    render(
        <MemoryRouter initialEntries={['/dashboard']}>
            <AppRoutes />
        </MemoryRouter>,
    );
    await waitFor(() => expect(streams).toHaveLength(1));
    await waitFor(() => expect(queueCalls()).toBeGreaterThan(0));
    await act(() => vi.advanceTimersByTimeAsync(LIVE_REFETCH_MS * 2)); // past any throttle
    const loaded = queueCalls();

    act(() => streams[0].end());
    await act(() => vi.advanceTimersByTimeAsync(LIVE_RETRY_BASE_MS + 50));
    expect(streams).toHaveLength(2);
    await waitFor(() => expect(queueCalls()).toBe(loaded + 1));
    await act(() => vi.advanceTimersByTimeAsync(LIVE_REFETCH_MS * 2));
    expect(queueCalls()).toBe(loaded + 1); // once
});

test('the detail page reloads its request when its stream reopens', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(Math, 'random').mockReturnValue(0);
    const sent = fakeApi((s) => {
        if (s.url.endsWith('/auth/refresh')) return { status: 200, data: session('dispatcher') };
        if (s.url.endsWith(`/requests/${REQUEST_ID}`))
            return { status: 200, data: crisisRequest() };
        return { status: 200, data: [] };
    });
    const loads = () => sent.filter((s) => s.url.endsWith(`/requests/${REQUEST_ID}`)).length;
    const streams = fakeStream();
    render(
        <MemoryRouter initialEntries={[`/requests/${REQUEST_ID}`]}>
            <AppRoutes />
        </MemoryRouter>,
    );
    await waitFor(() => expect(streams).toHaveLength(1));
    // The page's own first load, and one more for the first open.
    await waitFor(() => expect(loads()).toBe(2));

    act(() => streams[0].end());
    await act(() => vi.advanceTimersByTimeAsync(LIVE_RETRY_BASE_MS + 50));
    expect(streams).toHaveLength(2);
    await waitFor(() => expect(loads()).toBe(3));
});

// ----- the throttled refetch -----

test('throttle runs at once, then at most once per wait, with one run for a burst', () => {
    vi.useFakeTimers();
    const fn = vi.fn();
    const call = throttle(fn, 1000);
    call();
    expect(fn).toHaveBeenCalledTimes(1);
    call();
    call();
    call();
    expect(fn).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(1000);
    expect(fn).toHaveBeenCalledTimes(2); // the burst, once
    vi.advanceTimersByTime(5000);
    expect(fn).toHaveBeenCalledTimes(2);
    call();
    call.cancel();
    call();
    expect(fn).toHaveBeenCalledTimes(4);
});

test('the dashboard refetches the queue for request events, at most once every 2 s', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    useStore.setState({ requests: [], backendStatus: 'checking', held: [], drafts: {} });
    const sent = fakeApi((s) => {
        if (s.url.endsWith('/auth/refresh')) return { status: 200, data: session('dispatcher') }; // the restore on load
        if (s.url.endsWith('/health')) return { status: 200, data: { status: 'healthy' } };
        return { status: 200, data: [] };
    });
    const queueCalls = () => sent.filter((s) => s.url.includes('/requests/queue')).length;
    const streams = fakeStream();
    // Signed in by the app's own restore on load (the fake refresh above).
    render(
        <MemoryRouter initialEntries={['/dashboard']}>
            <AppRoutes />
        </MemoryRouter>,
    );
    await screen.findByRole('heading', { name: 'Dispatcher dashboard' });
    await waitFor(() => expect(streams).toHaveLength(1));
    await waitFor(() => expect(queueCalls()).toBeGreaterThan(0)); // the first load
    // Past the throttle window the stream's opening refetch started.
    await act(() => vi.advanceTimersByTimeAsync(LIVE_REFETCH_MS * 2));
    const loaded = queueCalls();

    act(() => streams[0].send(event('resource_changed', 'x'))); // doesn't change the queue
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(queueCalls()).toBe(loaded);

    act(() => {
        for (let i = 0; i < 5; i++) streams[0].send(event('request_changed', `r${i}`));
    });
    await waitFor(() => expect(queueCalls()).toBe(loaded + 1)); // at once
    await act(() => vi.advanceTimersByTimeAsync(LIVE_REFETCH_MS - 100));
    expect(queueCalls()).toBe(loaded + 1);
    await act(() => vi.advanceTimersByTimeAsync(200));
    expect(queueCalls()).toBe(loaded + 2); // the rest of the burst, once
});

test('the detail page refetches its request when an event names it, and only then', async () => {
    const sent = fakeApi((s) => {
        if (s.url.endsWith('/auth/refresh')) return { status: 200, data: session('dispatcher') };
        if (s.url.endsWith(`/requests/${REQUEST_ID}`))
            return { status: 200, data: crisisRequest() };
        return { status: 200, data: [] };
    });
    const loads = () => sent.filter((s) => s.url.endsWith(`/requests/${REQUEST_ID}`)).length;
    const streams = fakeStream();
    render(
        <MemoryRouter initialEntries={[`/requests/${REQUEST_ID}`]}>
            <AppRoutes />
        </MemoryRouter>,
    );
    await waitFor(() => expect(streams).toHaveLength(1));
    await waitFor(() => expect(loads()).toBeGreaterThan(0));
    await new Promise((r) => setTimeout(r, 50));
    const loaded = loads();

    act(() => streams[0].send(event('request_changed', 'another-request')));
    act(() => streams[0].send(event('resource_changed', REQUEST_ID)));
    await new Promise((r) => setTimeout(r, 50));
    expect(loads()).toBe(loaded);

    act(() => streams[0].send(event('request_changed', REQUEST_ID)));
    await waitFor(() => expect(loads()).toBe(loaded + 1));
});

// ----- the resource screens -----

test('the resource list refetches on resource events, throttled, and when its stream opens', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const sent = fakeApi((s) => {
        if (s.url.endsWith('/auth/refresh')) return { status: 200, data: session('dispatcher') };
        return { status: 200, data: [] };
    });
    const lists = () => sent.filter((s) => /\/resources$/.test(s.url)).length;
    const streams = fakeStream();
    render(
        <MemoryRouter initialEntries={['/resources']}>
            <AppRoutes />
        </MemoryRouter>,
    );
    await waitFor(() => expect(streams).toHaveLength(1));
    // The page's own first load, and one more for the stream opening.
    await waitFor(() => expect(lists()).toBe(2));
    await act(() => vi.advanceTimersByTimeAsync(LIVE_REFETCH_MS * 2));
    const loaded = lists();

    act(() => streams[0].send(event('request_changed', 'r1'))); // the queue's, not the list's
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(lists()).toBe(loaded);

    act(() => {
        for (let i = 0; i < 4; i++) streams[0].send(event('resource_changed', `x${i}`));
    });
    await waitFor(() => expect(lists()).toBe(loaded + 1)); // at once
    await act(() => vi.advanceTimersByTimeAsync(LIVE_REFETCH_MS + 100));
    expect(lists()).toBe(loaded + 2); // the rest of the burst, once
});

test('the resource page reloads when an event names its resource, and when its stream opens', async () => {
    const sent = fakeApi((s) => {
        if (s.url.endsWith('/auth/refresh')) return { status: 200, data: session('dispatcher') };
        if (s.url.endsWith(`/resources/${RESOURCE_ID}`)) return { status: 200, data: resource() };
        return { status: 200, data: [] };
    });
    const loads = () => sent.filter((s) => s.url.endsWith(`/resources/${RESOURCE_ID}`)).length;
    const streams = fakeStream();
    render(
        <MemoryRouter initialEntries={[`/resources/${RESOURCE_ID}`]}>
            <AppRoutes />
        </MemoryRouter>,
    );
    await waitFor(() => expect(streams).toHaveLength(1));
    await waitFor(() => expect(loads()).toBe(2)); // its first load, and the stream opening
    await new Promise((r) => setTimeout(r, 50));

    act(() => streams[0].send(event('resource_changed', 'another-resource')));
    act(() => streams[0].send(event('request_changed', RESOURCE_ID)));
    await new Promise((r) => setTimeout(r, 50));
    expect(loads()).toBe(2);

    act(() => streams[0].send(event('resource_changed', RESOURCE_ID)));
    await waitFor(() => expect(loads()).toBe(3));
});

// ----- the live indicator -----

function WithIndicator() {
    return (
        <>
            <Listener onEvent={() => {}} />
            <LiveStatus />
        </>
    );
}
const indicator = () => screen.getByRole('status');

test('the indicator says Live once a stream opens, and nothing while signed out', async () => {
    fakeStream();
    const { unmount } = render(<WithIndicator />);
    await new Promise((r) => setTimeout(r, 20));
    expect(indicator()).toHaveTextContent(''); // signed out: no stream, nothing shown
    unmount();

    signInAs('dispatcher');
    render(<WithIndicator />);
    await waitFor(() => expect(indicator()).toHaveTextContent('Live'));
});

test('the token-expiry reconnect never shows "Reconnecting"', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(Math, 'random').mockReturnValue(0); // the longest backoff: the full base wait
    const streams = fakeStream();
    signInAs('dispatcher');
    render(<WithIndicator />);
    await waitFor(() => expect(indicator()).toHaveTextContent('Live'));
    expect(LIVE_STATUS_GRACE_MS).toBeGreaterThan(3 * LIVE_RETRY_BASE_MS);

    act(() => streams[0].end()); // the token expired: the server ends the stream
    for (let t = 0; t < LIVE_RETRY_BASE_MS + 100; t += 100) {
        await act(() => vi.advanceTimersByTimeAsync(100));
        expect(indicator()).toHaveTextContent('Live');
    }
    expect(streams).toHaveLength(2); // reconnected
    await act(() => vi.advanceTimersByTimeAsync(LIVE_STATUS_GRACE_MS * 2));
    expect(indicator()).toHaveTextContent('Live');
});

test('a server that stays down shows "Reconnecting" after the grace, and Live when back', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(Math, 'random').mockReturnValue(0);
    let down = false;
    const streams = fakeStream(() => (down ? 503 : 200));
    signInAs('dispatcher');
    render(<WithIndicator />);
    await waitFor(() => expect(indicator()).toHaveTextContent('Live'));

    down = true;
    act(() => streams[0].end());
    await waitFor(() => expect(useLiveState.getState().state).toBe('reconnecting'));
    await act(() => vi.advanceTimersByTimeAsync(0)); // React commits it: the grace starts now
    await act(() => vi.advanceTimersByTimeAsync(LIVE_STATUS_GRACE_MS - 200));
    expect(indicator()).toHaveTextContent('Live'); // still inside the grace
    await act(() => vi.advanceTimersByTimeAsync(400));
    expect(indicator()).toHaveTextContent('Reconnecting… updates paused');
    expect(indicator().querySelector('svg')).not.toBeNull(); // an icon, not colour alone

    down = false;
    await act(() => vi.advanceTimersByTimeAsync(LIVE_RETRY_MAX_MS));
    expect(indicator()).toHaveTextContent('Live');
});

test('a hidden tab shows nothing', async () => {
    fakeStream();
    signInAs('dispatcher');
    render(<WithIndicator />);
    await waitFor(() => expect(indicator()).toHaveTextContent('Live'));
    setVisible(false);
    expect(indicator()).toHaveTextContent('');
    setVisible(true);
    await waitFor(() => expect(indicator()).toHaveTextContent('Live'));
});
