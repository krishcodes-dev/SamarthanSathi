import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import useStore, {
    HEALTH_MAX_ATTEMPTS,
    HEALTH_RETRY_DELAY_MS,
    WAKE_NOTICE_MS,
} from '../store/useStore';
import { fakeApi, type Sent } from '../test/fakeApi';
import { match, queueItem, REQUEST_ID, RESOURCE_ID } from '../test/data';
import Dashboard from './Dashboard';

beforeEach(() => {
    useStore.setState({ requests: [], resourceMatches: {}, backendStatus: 'checking' });
});
afterEach(() => {
    vi.useRealTimers();
});

function renderDashboard() {
    render(
        <MemoryRouter>
            <Dashboard />
        </MemoryRouter>,
    );
}

test('the queue refreshes after a successful dispatch', async () => {
    let dispatched = false;
    const sent = fakeApi((req: Sent) => {
        if (req.url.endsWith('/queue')) {
            const item = queueItem({ quantity: 2 });
            return { status: 200, data: [dispatched ? { ...item, status: 'in_progress' } : item] };
        }
        if (req.url.endsWith('/matches')) return { status: 200, data: [match()] };
        if (req.url.includes('/dispatch/')) {
            dispatched = true;
            return { status: 201, data: {} };
        }
        return { status: 200, data: {} };
    });
    renderDashboard();
    await userEvent.click(await screen.findByRole('button', { name: /Find Resources/ }));
    await userEvent.click(await screen.findByRole('button', { name: /Dispatch Resource/ }));
    await userEvent.click(screen.getByRole('button', { name: /Dispatch Resource/ }));

    expect(await screen.findByText('in progress')).toBeInTheDocument();
    const urls = sent.map((s) => `${s.method} ${s.url.replace(/^.*\/api\/v1/, '')}`);
    const dispatchAt = urls.indexOf(`POST /requests/${REQUEST_ID}/dispatch/${RESOURCE_ID}`);
    expect(dispatchAt).toBeGreaterThan(-1);
    expect(urls.slice(dispatchAt + 1)).toContain('GET /requests/queue');
});

const isHealth = (req: Sent) => req.url.endsWith('/health');

test('it starts in a checking state, not offline', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fakeApi(() => new Promise(() => {})); // /health never answers
    renderDashboard();
    expect(screen.getByText('Connecting')).toBeInTheDocument();
    expect(screen.queryByText('Backend unreachable.')).not.toBeInTheDocument();
    expect(screen.queryByText(/Waking the server/)).not.toBeInTheDocument();
});

test('a slow first /health shows the waking message, then the queue loads', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let answer: () => void = () => {};
    const sent = fakeApi((req: Sent) => {
        if (isHealth(req)) return new Promise((r) => (answer = () => r({ status: 200, data: {} })));
        return { status: 200, data: [queueItem()] };
    });
    renderDashboard();
    await act(() => vi.advanceTimersByTimeAsync(WAKE_NOTICE_MS));
    expect(screen.getByText(/Waking the server/)).toBeInTheDocument();
    expect(sent.filter((s) => s.url.endsWith('/queue'))).toHaveLength(0);

    await act(async () => answer());
    expect(await screen.findByText('Online')).toBeInTheDocument();
    expect(await screen.findByText(/Open requests \(1\)/)).toBeInTheDocument();
    expect(screen.queryByText(/Waking the server/)).not.toBeInTheDocument();
});

test('failed health checks are retried while the server wakes', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let failures = 2;
    const sent = fakeApi((req: Sent) => {
        if (isHealth(req))
            return failures-- > 0 ? { status: 502, data: {} } : { status: 200, data: {} };
        return { status: 200, data: [queueItem()] };
    });
    renderDashboard();
    expect(await screen.findByText(/Waking the server/)).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(2 * HEALTH_RETRY_DELAY_MS));
    expect(await screen.findByText(/Open requests \(1\)/)).toBeInTheDocument();
    expect(sent.filter(isHealth)).toHaveLength(3);
    expect(screen.queryByText('Backend unreachable.')).not.toBeInTheDocument();
});

test('"Backend unreachable" only after every retry fails, and names no hard-coded host', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const sent = fakeApi(() => ({ status: 503, data: { detail: 'Unhealthy: database' } }));
    renderDashboard();
    await act(() => vi.advanceTimersByTimeAsync((HEALTH_MAX_ATTEMPTS - 2) * HEALTH_RETRY_DELAY_MS));
    expect(screen.queryByText('Backend unreachable.')).not.toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(2 * HEALTH_RETRY_DELAY_MS));
    const banner = await screen.findByText('Backend unreachable.');
    expect(banner.parentElement).not.toHaveTextContent('localhost');
    expect(sent.filter(isHealth)).toHaveLength(HEALTH_MAX_ATTEMPTS);
    expect(screen.getByText('Offline')).toBeInTheDocument();
});

test('the match cards show the new stock after a dispatch', async () => {
    let stock = 5;
    const sent = fakeApi((req: Sent) => {
        if (req.url.endsWith('/queue')) return { status: 200, data: [queueItem({ quantity: 2 })] };
        if (req.url.endsWith('/matches')) return { status: 200, data: [match(stock)] };
        if (req.url.includes('/dispatch/')) {
            stock -= 2;
            return { status: 201, data: {} };
        }
        return { status: 200, data: {} };
    });
    renderDashboard();
    await userEvent.click(await screen.findByRole('button', { name: /Find Resources/ }));
    expect(await screen.findByText('5 units available')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Dispatch Resource/ }));
    await userEvent.click(screen.getByRole('button', { name: /Dispatch Resource/ }));

    expect(await screen.findByText('3 units available')).toBeInTheDocument();
    const matchCalls = sent.filter((s) => s.url.endsWith(`/requests/${REQUEST_ID}/matches`));
    expect(matchCalls).toHaveLength(2);
});

test('the feedback form stays when the dispatched resource drops out of the matches', async () => {
    let dispatched = false;
    fakeApi((req: Sent) => {
        if (req.url.endsWith('/queue')) return { status: 200, data: [queueItem({ quantity: 5 })] };
        if (req.url.endsWith('/matches'))
            return { status: 200, data: dispatched ? [] : [match(5)] };
        if (req.url.includes('/dispatch/')) {
            dispatched = true; // all 5 units: the resource is no longer matchable
            return { status: 201, data: {} };
        }
        return { status: 200, data: {} };
    });
    renderDashboard();
    await userEvent.click(await screen.findByRole('button', { name: /Find Resources/ }));
    await userEvent.click(await screen.findByRole('button', { name: /Dispatch Resource/ }));
    await userEvent.click(screen.getByRole('button', { name: /Dispatch Resource/ }));

    expect(await screen.findByText('No matching resources found nearby.')).toBeInTheDocument();
    expect(screen.getByText('How was this match?')).toBeInTheDocument();
});

test('a stored non-request shows a plain "not a request" label', async () => {
    fakeApi((req: Sent) => {
        if (req.url.endsWith('/queue')) {
            return {
                status: 200,
                data: [queueItem({ need_type: null, flags: ['not_a_request'] })],
            };
        }
        return { status: 200, data: {} };
    });
    renderDashboard();
    const label = await screen.findByText('not a request');
    expect(label.querySelector('svg')).toBeNull();
});

test('a queue card leads with urgency as a label, then what, where and how long ago', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date('2026-12-09T10:05:00Z'));
    fakeApi((req: Sent) => ({
        status: 200,
        data: isHealth(req) ? {} : [queueItem({ quantity: 2 })],
    }));
    renderDashboard();
    const card = await screen.findByRole('article');
    // The level is text, not only a colour.
    expect(within(card).getByText('U1 Critical')).toBeInTheDocument();
    expect(within(card).getByRole('heading', { level: 3 })).toHaveTextContent('Medical · 2 needed');
    expect(within(card).getByText('Bandra Station')).toBeInTheDocument();
    expect(within(card).getByText('5 min ago')).toBeInTheDocument();
});

test('Escape closes the report form', async () => {
    fakeApi((req: Sent) => ({ status: 200, data: isHealth(req) ? {} : [] }));
    renderDashboard();
    await userEvent.click(await screen.findByRole('button', { name: /New report/ }));
    expect(screen.getByRole('dialog', { name: 'New report' })).toBeInTheDocument();
    expect(screen.getByLabelText(/What is happening/)).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});
