import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import useStore, {
    HEALTH_MAX_ATTEMPTS,
    HEALTH_RETRY_DELAY_MS,
    WAKE_NOTICE_MS,
} from '../store/useStore';
import { fakeApi, type Sent } from '../test/fakeApi';
import {
    crisisRequest,
    dispatched as dispatchResult,
    leaveAndReturn,
    match,
    matches,
    queueItem,
    REFERENCE_CODE,
    REQUEST_ID,
    RESOURCE_ID,
    signInAs,
} from '../test/data';
import Dashboard from './Dashboard';

beforeEach(() => {
    useStore.setState({ requests: [], resourceMatches: {}, backendStatus: 'checking', held: [] });
});
afterEach(() => {
    vi.useRealTimers();
});

// Opened on the request, as from a link: its detail is beside the queue (the workspace, 9C).
function renderDashboard(path = `/dashboard?request=${REQUEST_ID}`) {
    render(
        <MemoryRouter initialEntries={[path]}>
            <Dashboard />
        </MemoryRouter>,
    );
}

test('the queue refreshes after a successful dispatch', async () => {
    let dispatched = false;
    const sent = fakeApi((req: Sent) => {
        if (req.url.endsWith('/queue')) {
            const item = queueItem({ quantity: 2 });
            const after = { ...item, status: 'in_progress', fulfilled_quantity: 1 };
            return { status: 200, data: [dispatched ? after : item] };
        }
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([match()], 2) };
        if (req.url.includes('/dispatch/')) {
            dispatched = true;
            return { status: 201, data: dispatchResult(1) };
        }
        return { status: 200, data: {} };
    });
    renderDashboard();
    await userEvent.click(await screen.findByRole('button', { name: /Find Resources/ }));
    await userEvent.click(await screen.findByRole('button', { name: /Dispatch Resource/ }));
    await userEvent.click(screen.getByRole('button', { name: /Dispatch Resource/ }));

    const detail = within(screen.getByRole('region', { name: `Request ${REFERENCE_CODE}` }));
    expect(await detail.findByText('In progress')).toBeInTheDocument();
    expect(detail.getByText('1 of 2 sent')).toBeInTheDocument();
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
    expect(await screen.findByText('Showing 1 of 1 requests in this list')).toBeInTheDocument();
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
    expect(await screen.findByText('Showing 1 of 1 requests in this list')).toBeInTheDocument();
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
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([match(stock)], 2) };
        if (req.url.includes('/dispatch/')) {
            stock -= 2;
            return { status: 201, data: dispatchResult(2) };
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
        if (req.url.endsWith('/queue')) return { status: 200, data: [queueItem({ quantity: 10 })] };
        if (req.url.endsWith('/matches'))
            return {
                status: 200,
                data: matches(dispatched ? [] : [match(5)], dispatched ? 5 : 10),
            };
        if (req.url.includes('/dispatch/')) {
            dispatched = true; // all 5 units: the resource is no longer matchable
            return { status: 201, data: dispatchResult(5) };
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

test('after a partial dispatch, the next Units field suggests the new remaining need', async () => {
    let remaining = 10;
    const other = { ...match(50), resource_id: 'other', provider_name: 'Second Hospital' };
    fakeApi((req: Sent) => {
        if (req.url.endsWith('/queue')) return { status: 200, data: [queueItem({ quantity: 10 })] };
        if (req.url.endsWith('/matches'))
            return { status: 200, data: matches([match(50), other], remaining) };
        if (req.url.includes('/dispatch/')) {
            remaining -= 4;
            return { status: 201, data: dispatchResult(4) };
        }
        return { status: 200, data: {} };
    });
    renderDashboard();
    await userEvent.click(await screen.findByRole('button', { name: /Find Resources/ }));
    await userEvent.click((await screen.findAllByRole('button', { name: /Dispatch Resource/ }))[0]);
    expect(screen.getByRole('spinbutton')).toHaveValue(10);
    await userEvent.clear(screen.getByRole('spinbutton'));
    await userEvent.type(screen.getByRole('spinbutton'), '4');
    await userEvent.click(screen.getAllByRole('button', { name: /Dispatch Resource/ })[0]);
    expect(await screen.findByText('Dispatched')).toBeInTheDocument();

    // The second card was mounted before the dispatch; it must use the refetched remaining 6.
    await waitFor(() =>
        expect(useStore.getState().resourceMatches[REQUEST_ID]?.remaining_quantity).toBe(6),
    );
    await userEvent.click(screen.getByRole('button', { name: /Dispatch Resource/ }));
    expect(screen.getByRole('spinbutton')).toHaveValue(6);
});

test('a dispatch that meets the need keeps the card until the feedback is done', async () => {
    let fulfilled = false;
    const sent = fakeApi((req: Sent) => {
        // Once fulfilled, the real default queue no longer lists the request.
        if (req.url.endsWith('/queue'))
            return { status: 200, data: fulfilled ? [] : [queueItem({ quantity: 3 })] };
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([match(5)], 3) };
        if (req.url.includes('/dispatch/')) {
            fulfilled = true;
            return { status: 201, data: dispatchResult(3, 'fulfilled') };
        }
        return { status: 200, data: {} };
    });
    renderDashboard();
    await userEvent.click(await screen.findByRole('button', { name: /Find Resources/ }));
    await userEvent.click(await screen.findByRole('button', { name: /Dispatch Resource/ }));
    await userEvent.click(screen.getByRole('button', { name: /Dispatch Resource/ }));

    expect(await screen.findByText(/Need met/)).toBeInTheDocument();
    expect(screen.getByText('Fulfilled')).toBeInTheDocument();
    expect(screen.getByText('3 of 3 sent')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Dispatch Resource/ })).not.toBeInTheDocument();
    const calls = () => sent.filter((s) => s.method === 'GET' && !isHealth(s)).length;
    const before = calls(); // no refetch yet: the matches would be a 409, the card would go

    await userEvent.click(screen.getByRole('button', { name: 'Skip' }));
    expect(await screen.findByText('No open requests')).toBeInTheDocument();
    expect(calls()).toBe(before + 1);
});

test.each([
    ['new', 'New'],
    ['in_progress', 'In progress'],
    ['fulfilled', 'Fulfilled'],
] as const)('a %s request is labelled "%s"', async (status, label) => {
    fakeApi((req: Sent) => ({
        status: 200,
        data: isHealth(req) ? {} : [queueItem({}, { status })],
    }));
    renderDashboard();
    expect(await within(await screen.findByRole('article')).findByText(label)).toBeInTheDocument();
});

test('"n of m sent" shows only when the requested quantity is known', async () => {
    fakeApi((req: Sent) => ({
        status: 200,
        data: isHealth(req)
            ? {}
            : [
                  queueItem({ quantity: 4 }, { id: 'a', fulfilled_quantity: 1 }),
                  queueItem({}, { id: 'b', fulfilled_quantity: 2 }),
              ],
    }));
    renderDashboard();
    // In the queue's rows.
    const list = await screen.findByRole('list', { name: /Open requests/ });
    const [known, unknown] = within(list).getAllByRole('button');
    expect(within(known).getByText('1 of 4 sent')).toBeInTheDocument();
    expect(within(unknown).queryByText(/sent$/)).not.toBeInTheDocument();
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

test('the "Need met" notice keeps the feedback form and adds Close and View details', async () => {
    let state: 'open' | 'fulfilled' | 'closed' = 'open';
    const sent = fakeApi((req: Sent) => {
        if (req.url.endsWith('/queue'))
            return { status: 200, data: state === 'open' ? [queueItem({ quantity: 3 })] : [] };
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([match(5)], 3) };
        if (req.url.includes('/dispatch/')) {
            state = 'fulfilled';
            return { status: 201, data: dispatchResult(3, 'fulfilled') };
        }
        if (req.url.endsWith('/status')) {
            state = 'closed';
            return { status: 200, data: {} };
        }
        return { status: 200, data: {} };
    });
    renderDashboard();
    await userEvent.click(await screen.findByRole('button', { name: /Find Resources/ }));
    await userEvent.click(await screen.findByRole('button', { name: /Dispatch Resource/ }));
    await userEvent.click(screen.getByRole('button', { name: /Dispatch Resource/ }));

    const notice = await screen.findByText(/Need met/);
    const box = notice.closest('[role="status"]') as HTMLElement;
    expect(within(box).getByRole('link', { name: /View details/ })).toHaveAttribute(
        'href',
        `/requests/${REQUEST_ID}`,
    );
    expect(screen.getByRole('button', { name: 'Skip' })).toBeInTheDocument(); // feedback stays
    expect(screen.queryByRole('button', { name: /Find Resources/ })).not.toBeInTheDocument();

    await userEvent.click(within(box).getByRole('button', { name: 'Close request' }));
    expect(await screen.findByText('No open requests')).toBeInTheDocument();
    const post = sent.find((s) => s.url.endsWith('/status'))!;
    expect(post.body).toEqual({ status: 'closed' });
    expect(sent.slice(sent.indexOf(post) + 1).some((s) => s.url.endsWith('/queue'))).toBe(true);
});

test.each(['fulfilled', 'closed', 'cancelled', 'duplicate'] as const)(
    'a %s card offers no Find Resources, only its details',
    async (status) => {
        fakeApi((req: Sent) =>
            req.url.endsWith('/queue')
                ? { status: 200, data: [queueItem({ quantity: 3 }, { status })] }
                : { status: 200, data: {} },
        );
        renderDashboard();
        const details = await screen.findByRole('link', { name: /View details/ });
        expect(details).toHaveAttribute('href', `/requests/${REQUEST_ID}`);
        expect(screen.queryByRole('button', { name: /Find Resources/ })).not.toBeInTheDocument();
    },
);

test('the header offers Providers and the Audit log to an admin only', async () => {
    fakeApi(() => ({ status: 200, data: [] }));
    signInAs('admin');
    renderDashboard();
    expect(screen.getByRole('link', { name: 'Resources' })).toHaveAttribute('href', '/resources');
    expect(screen.getByRole('link', { name: 'Providers' })).toHaveAttribute(
        'href',
        '/admin/providers',
    );
    expect(screen.getByRole('link', { name: 'Audit log' })).toHaveAttribute('href', '/admin/audit');
    cleanup();
    signInAs('dispatcher');
    renderDashboard();
    expect(screen.getByRole('link', { name: 'Resources' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Providers' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Audit log' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Sign out/ })).toBeInTheDocument();
});

test('coming back to the tab refetches the queue but keeps a card whose feedback form is open', async () => {
    const OTHER = '33333333-3333-3333-3333-333333333333';
    let state: 'open' | 'fulfilled' = 'open';
    const sent = fakeApi((req: Sent) => {
        if (req.url.endsWith('/queue'))
            return {
                status: 200,
                data:
                    state === 'open'
                        ? [
                              queueItem({ quantity: 3 }),
                              queueItem({}, { id: OTHER, raw_text: 'Water needed in Kurla' }),
                          ]
                        : [], // ours is fulfilled; someone else cancelled the other meanwhile
            };
        if (req.url.endsWith('/matches')) return { status: 200, data: matches([match(5)], 3) };
        if (req.url.includes('/dispatch/')) {
            state = 'fulfilled';
            return { status: 201, data: dispatchResult(3, 'fulfilled') };
        }
        return { status: 200, data: {} };
    });
    renderDashboard();
    const ours = (await screen.findByText(/Medical emergency/)).closest('article') as HTMLElement;
    await userEvent.click(within(ours).getByRole('button', { name: /Find Resources/ }));
    await userEvent.click(await within(ours).findByRole('button', { name: /Dispatch Resource/ }));
    await userEvent.click(within(ours).getByRole('button', { name: /Dispatch Resource/ }));
    await within(ours).findByText(/Need met/);
    const queueCalls = () => sent.filter((s) => s.url.endsWith('/queue')).length;
    const before = queueCalls();

    act(() => leaveAndReturn());
    await waitFor(() =>
        expect(screen.queryByText('Water needed in Kurla')).not.toBeInTheDocument(),
    );
    expect(queueCalls()).toBe(before + 1);
    expect(screen.getByText(/Need met/)).toBeInTheDocument(); // held: its feedback form is open
    expect(screen.getByRole('button', { name: 'Skip' })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Skip' }));
    expect(await screen.findByText('No open requests')).toBeInTheDocument();
});

test('a hidden tab never refetches by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const sent = fakeApi(() => ({ status: 200, data: [queueItem()] }));
    renderDashboard();
    await screen.findByText(/Medical emergency/);
    const before = sent.length;
    await act(() => vi.advanceTimersByTimeAsync(10 * 60_000)); // ten minutes: no polling
    expect(sent.length).toBe(before);
});

// ----- Phase 8A: reference codes and masked numbers -----

const MASKED = {
    raw_text: 'Medical emergency at Bandra Station, call +•• ••••• •••10',
    contact: '+••••••••••10',
};

test('a card shows the reference code and the numbers as the API masked them', async () => {
    fakeApi((req: Sent) => ({
        status: 200,
        data: isHealth(req)
            ? {}
            : [queueItem({ contact: MASKED.contact }, { raw_text: MASKED.raw_text })],
    }));
    renderDashboard();
    const card = await screen.findByRole('article');
    expect(within(card).getByTitle('Reference code')).toHaveTextContent(REFERENCE_CODE);
    expect(within(card).getByText(MASKED.contact)).toBeInTheDocument();
    expect(within(card).getByText(`“${MASKED.raw_text}”`)).toBeInTheDocument();
    expect(card).not.toHaveTextContent(/\d{3}/); // no run of digits from a phone number is left
});

test('each card says which channel the request came in on', async () => {
    fakeApi((req: Sent) => ({
        status: 200,
        data: isHealth(req)
            ? {}
            : [
                  queueItem({}, { id: 'a', reference_code: 'AAAA-AAAA', channel: 'telegram' }),
                  queueItem({}, { id: 'b', reference_code: 'BBBB-BBBB', channel: 'web' }),
                  queueItem({}, { id: 'c', reference_code: 'CCCC-CCCC', channel: 'whatsapp' }),
              ],
    }));
    // The open request's detail says it.
    for (const [id, label] of [
        ['a', 'Telegram'],
        ['b', 'Web'],
        ['c', 'WhatsApp'],
    ]) {
        renderDashboard(`/dashboard?request=${id}`);
        const card = await screen.findByRole('article');
        expect(within(card).getByTitle(`Reported on ${label}`)).toHaveTextContent(label);
        cleanup();
    }
});

function renderWithRequestPage() {
    render(
        <MemoryRouter initialEntries={['/dashboard']}>
            <Routes>
                <Route path="/dashboard" element={<Dashboard />} />
                <Route path="/requests/:id" element={<p>Request page {REQUEST_ID}</p>} />
            </Routes>
        </MemoryRouter>,
    );
}

test('find by code opens the request', async () => {
    const sent = fakeApi((req: Sent) => {
        if (isHealth(req)) return { status: 200, data: {} };
        if (req.url.includes('/by-code/')) return { status: 200, data: crisisRequest() };
        return { status: 200, data: [] };
    });
    renderWithRequestPage();
    await userEvent.type(await screen.findByLabelText('Find by code'), 'k7m2 9qxa');
    await userEvent.click(screen.getByRole('button', { name: 'Find' }));
    expect(await screen.findByText(`Request page ${REQUEST_ID}`)).toBeInTheDocument();
    expect(sent.some((s) => s.url.endsWith('/requests/by-code/k7m2%209qxa'))).toBe(true);
});

test('find by code shows the API’s answer for an unknown code', async () => {
    fakeApi((req: Sent) => {
        if (isHealth(req)) return { status: 200, data: {} };
        if (req.url.includes('/by-code/'))
            return { status: 404, data: { detail: "No request has the code 'ZZZZ-ZZZZ'" } };
        return { status: 200, data: [] };
    });
    renderWithRequestPage();
    await userEvent.type(await screen.findByLabelText('Find by code'), 'ZZZZ-ZZZZ');
    await userEvent.click(screen.getByRole('button', { name: 'Find' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
        "No request has the code 'ZZZZ-ZZZZ'",
    );
});

test('New report stays open once sent, to show the code, and refreshes the queue', async () => {
    const sent = fakeApi((req: Sent) => {
        if (isHealth(req)) return { status: 200, data: {} };
        if (req.url.endsWith('/preview'))
            return {
                status: 200,
                data: {
                    preview_id: 'p1',
                    raw_text: 'x',
                    flags: [],
                    extraction: { need_type: 'medical', location: 'Bandra Station' },
                    urgency_analysis: {
                        score: 90,
                        level: 'U1 - Critical',
                        reasoning: [],
                        confidence: 1,
                    },
                },
            };
        if (req.url.endsWith('/submit')) return { status: 201, data: crisisRequest() };
        if (req.url.endsWith('/feedback/user')) return { status: 201, data: { success: true } };
        return { status: 200, data: [] };
    });
    renderDashboard();
    await userEvent.click(await screen.findByRole('button', { name: /New report/ }));
    await userEvent.type(screen.getByLabelText(/What is happening/), 'Need an ambulance at Bandra');
    await userEvent.click(screen.getByRole('button', { name: /Review report/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Yes, send it' }));
    const dialog = screen.getByRole('dialog', { name: 'New report' });
    expect(await within(dialog).findByTestId('reference-code')).toHaveTextContent(REFERENCE_CODE);
    const queueFetches = sent.filter((s) => s.url.endsWith('/queue'));
    expect(queueFetches.length).toBeGreaterThanOrEqual(2); // on load, and after the report
});
