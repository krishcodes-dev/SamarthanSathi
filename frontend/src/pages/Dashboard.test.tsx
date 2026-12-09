import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, test } from 'vitest';
import useStore from '../store/useStore';
import { fakeApi, type Sent } from '../test/fakeApi';
import { match, queueItem, REQUEST_ID, RESOURCE_ID } from '../test/data';
import Dashboard from './Dashboard';

beforeEach(() => {
    useStore.setState({ requests: [], resourceMatches: {} });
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

test('the offline banner names no hard-coded host', async () => {
    fakeApi(() => ({ status: 503, data: { detail: 'Unhealthy: database' } }));
    renderDashboard();
    const banner = await screen.findByText('Backend Unreachable');
    expect(banner.parentElement).not.toHaveTextContent('localhost');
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
