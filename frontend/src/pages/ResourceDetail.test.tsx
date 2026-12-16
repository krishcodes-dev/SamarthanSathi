import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import type { AuditEvent, ResourceDispatch, Role } from '../api/client';
import { AppRoutes } from '../App';
import { ADMIN_NOTE } from '../components/AppShell';
import { fakeApi, type Sent } from '../test/fakeApi';
import { REQUEST_ID, RESOURCE_ID, resource, session } from '../test/data';

const RESOURCE = resource();
const DISPATCH: ResourceDispatch = {
    dispatch_id: 'd-1',
    request_id: REQUEST_ID,
    request_label: 'Medical · Bandra Station',
    quantity_dispatched: 2,
    dispatched_at: '2026-12-11T11:00:00Z',
    notes: 'Via the east gate',
};
const STOCK: AuditEvent = {
    id: 7,
    occurred_at: '2026-12-11T10:30:00Z',
    actor: 'u-admin',
    actor_email: 'admin@samarthansathi.demo',
    action: 'stock_changed',
    changes: {
        before: { quantity_available: 6 },
        after: { quantity_available: 4, change: -2, reason: 'damaged in transit' },
    },
};
const path = (s: Sent) => `${s.method} ${s.url.replace(/^.*\/api\/v1/, '')}`;

function open(role: Role) {
    const sent = fakeApi((s) => {
        if (s.url.endsWith('/auth/refresh')) return { status: 200, data: session(role) };
        if (path(s) === `GET /resources/${RESOURCE_ID}`) return { status: 200, data: RESOURCE };
        if (path(s) === `GET /resources/${RESOURCE_ID}/dispatches`)
            return { status: 200, data: [DISPATCH] };
        if (path(s) === `GET /resources/${RESOURCE_ID}/events`)
            return { status: 200, data: [STOCK] };
        return { status: 200, data: [] };
    });
    render(
        <MemoryRouter initialEntries={[`/resources/${RESOURCE_ID}`]}>
            <AppRoutes />
        </MemoryRouter>,
    );
    return sent;
}

test('the resource page shows the resource, where its units went, and its history', async () => {
    open('dispatcher');
    await waitFor(() => expect(document.title).toBe('Medical · Sion Hospital · SamarthanSathi'));
    const summary = screen.getByRole('region', { name: 'Summary' });
    expect(within(summary).getByText('4 units')).toBeInTheDocument();
    expect(within(summary).getByText('Units available')).toBeInTheDocument();
    expect(within(summary).getByText(/Sion \(19.0357, 72.8611\)/)).toBeInTheDocument();

    const dispatches = screen.getByRole('region', { name: 'Dispatches' });
    expect(within(dispatches).getByText('2 units')).toBeInTheDocument();
    expect(
        within(dispatches).getByRole('link', { name: 'Medical · Bandra Station' }),
    ).toHaveAttribute('href', `/requests/${REQUEST_ID}`);
    expect(within(dispatches).getByText('Via the east gate')).toBeInTheDocument();

    const timeline = screen.getByRole('region', { name: 'Timeline' });
    expect(
        within(timeline).getByText('Stock 6 → 4 units (−2): damaged in transit'),
    ).toBeInTheDocument();
    expect(within(timeline).getByText('by admin@samarthansathi.demo')).toBeInTheDocument();
});

test('a dispatcher gets no controls and no admin note on the resource page', async () => {
    const asDispatcher = open('dispatcher');
    await screen.findByRole('region', { name: 'Summary' });
    expect(screen.queryByRole('button', { name: 'Change stock' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Archive' })).not.toBeInTheDocument();
    expect(screen.queryByText(ADMIN_NOTE)).not.toBeInTheDocument();
    expect(asDispatcher.some((s) => path(s) === 'GET /providers')).toBe(false);
});

test('an admin gets the controls and the note on the resource page', async () => {
    open('admin');
    expect(await screen.findByRole('button', { name: 'Change stock' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Edit' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Archive' })).toBeInTheDocument();
    expect(screen.getByText(ADMIN_NOTE)).toBeInTheDocument();
});

test('Edit opens the Dialog named for the item: inline field errors, then the API refusal inline', async () => {
    const sent = open('admin');
    fakeApi((s) => {
        if (s.url.endsWith('/auth/refresh')) return { status: 200, data: session('admin') };
        if (path(s) === `PATCH /resources/${RESOURCE_ID}`)
            return { status: 409, data: { detail: 'The resource changed meanwhile' } };
        if (path(s) === 'GET /providers')
            return { status: 200, data: [{ id: 'p-1', name: 'Sion Hospital', created_at: '' }] };
        if (path(s) === `GET /resources/${RESOURCE_ID}`) return { status: 200, data: RESOURCE };
        return { status: 200, data: [] };
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Edit Sion Hospital at Sion' }));
    await userEvent.clear(dialog.getByLabelText('Place name'));
    await userEvent.click(dialog.getByRole('button', { name: 'Save changes' }));
    expect(dialog.getByLabelText('Place name')).toHaveAccessibleDescription('Enter a place name.');
    await userEvent.type(dialog.getByLabelText('Place name'), 'Sion East');
    await userEvent.click(dialog.getByRole('button', { name: 'Save changes' }));
    expect(await dialog.findByRole('alert')).toHaveTextContent(
        "Couldn't save the changes: The resource changed meanwhile",
    );
    expect(sent).toBeDefined();
});
