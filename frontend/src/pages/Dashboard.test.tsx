import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, test, vi } from 'vitest';
import useStore from '../store/useStore';
import { fakeApi, type Sent } from '../test/fakeApi';
import { match, queueItem, REQUEST_ID, RESOURCE_ID } from '../test/data';
import Dashboard from './Dashboard';

beforeEach(() => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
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
    vi.spyOn(console, 'error').mockImplementation(() => {});
    fakeApi(() => ({ status: 503, data: { detail: 'Unhealthy: database' } }));
    renderDashboard();
    const banner = await screen.findByText('Backend Unreachable');
    expect(banner.parentElement).not.toHaveTextContent('localhost');
});
