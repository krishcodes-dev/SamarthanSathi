import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import type { AuditLogItem } from '../../api/client';
import { fakeApi, type Sent } from '../../test/fakeApi';
import { REQUEST_ID, RESOURCE_ID, signInAs } from '../../test/data';
import AdminAudit, { AUDIT_PAGE_SIZE } from './AdminAudit';
import { ADMIN_NOTE } from '../../components/AppShell';

const item = (id: number, overrides: Partial<AuditLogItem> = {}): AuditLogItem => ({
    id,
    occurred_at: '2026-12-11T10:00:00Z',
    actor: 'u-admin',
    actor_email: 'admin@samarthansathi.demo',
    action: 'provider_renamed',
    changes: { before: { name: 'Sion' }, after: { name: 'Sion Hospital' } },
    entity_type: 'provider',
    entity_id: 'p-1',
    entity_label: 'Sion Hospital',
    resource_label: null,
    ...overrides,
});
const DISPATCHED = item(300, {
    action: 'dispatched',
    entity_type: 'request',
    entity_id: REQUEST_ID,
    entity_label: 'Water · Dadar',
    changes: { before: {}, after: { quantity: 3, resource_id: RESOURCE_ID } },
    resource_label: 'BMC Depot · Dadar',
});
const AUTOMATIC = item(299, {
    action: 'status_changed',
    entity_type: 'request',
    entity_id: REQUEST_ID,
    entity_label: 'Water · Dadar',
    changes: {
        before: { status: 'new' },
        after: { status: 'in_progress', automatic: true, cause: 'dispatch' },
    },
});
const STOCK = item(298, {
    action: 'stock_changed',
    entity_type: 'resource',
    entity_id: RESOURCE_ID,
    entity_label: 'BMC Depot · Dadar',
    changes: { before: {}, after: { change: 5, quantity_available: 9, reason: 'truck' } },
});

// A full first page (so "Load older" shows), then a short second one.
const firstPage = [DISPATCHED, AUTOMATIC, STOCK].concat(
    Array.from({ length: AUDIT_PAGE_SIZE - 3 }, (_, i) => item(297 - i)),
);
const OLDEST = item(10, { changes: { before: { name: 'A' }, after: { name: 'Oldest name' } } });

function openLog() {
    signInAs('admin');
    const sent = fakeApi((s: Sent) => {
        const params = s.params as { before_id?: number };
        return { status: 200, data: params.before_id ? [OLDEST] : firstPage };
    });
    render(
        <MemoryRouter>
            <AdminAudit />
        </MemoryRouter>,
    );
    return sent;
}

test('each row says what, about what, by whom and when, newest first', async () => {
    openLog();
    const rows = within(await screen.findByRole('list', { name: 'Audit events' })).getAllByRole(
        'listitem',
    );
    expect(rows).toHaveLength(AUDIT_PAGE_SIZE);
    expect(screen.queryByText(ADMIN_NOTE)).not.toBeInTheDocument(); // a log changes nothing
    const [dispatch, automatic, stock] = rows;

    expect(within(dispatch).getByRole('link', { name: 'Water · Dadar' })).toHaveAttribute(
        'href',
        `/requests/${REQUEST_ID}`,
    );
    expect(within(dispatch).getByText('Dispatched 3 units from BMC Depot · Dadar')).toBeTruthy();
    expect(within(dispatch).getByText('by admin@samarthansathi.demo')).toBeTruthy();
    // An automatic change names its cause, not a person.
    expect(
        within(automatic).getByText('Marked in progress automatically after the first dispatch'),
    ).toBeTruthy();
    expect(within(automatic).getByText('Automatic')).toBeTruthy();
    expect(within(stock).getByRole('link', { name: 'BMC Depot · Dadar' })).toHaveAttribute(
        'href',
        `/resources/${RESOURCE_ID}`,
    );
    expect(within(stock).getByText('Stock 4 → 9 units (+5): truck')).toBeTruthy();
    expect(within(rows[3]).getByRole('link', { name: 'Sion Hospital' })).toHaveAttribute(
        'href',
        '/admin/providers',
    );
    // When, with the exact time on hover.
    expect(within(dispatch).getByText(/ago|just now/i).tagName).toBe('TIME');
});

test('the type filter asks for one kind; "Load older" pages back from the last id', async () => {
    const sent = openLog();
    await screen.findByRole('list', { name: 'Audit events' });
    const audits = () => sent.filter((s) => s.url.endsWith('/audit'));
    expect(audits()[0].params).toEqual({
        limit: AUDIT_PAGE_SIZE,
        entity_type: undefined,
        before_id: undefined,
    });

    await userEvent.click(screen.getByRole('button', { name: 'Load older' }));
    expect(await screen.findByText('Renamed from A to Oldest name')).toBeInTheDocument();
    expect(audits().at(-1)?.params).toMatchObject({ before_id: firstPage.at(-1)?.id });
    // Added below the first page; a short page means there is nothing older.
    expect(screen.getAllByRole('listitem')).toHaveLength(AUDIT_PAGE_SIZE + 1);
    expect(screen.queryByRole('button', { name: 'Load older' })).not.toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText('Show'), 'resource');
    await waitFor(() =>
        expect(audits().at(-1)?.params).toEqual({
            limit: AUDIT_PAGE_SIZE,
            entity_type: 'resource',
            before_id: undefined,
        }),
    );
    // A new filter starts again from the newest page.
    await waitFor(() => expect(screen.getAllByRole('listitem')).toHaveLength(AUDIT_PAGE_SIZE));

    const before = audits().length;
    await userEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    await waitFor(() => expect(audits()).toHaveLength(before + 1));
    expect(audits().at(-1)?.params).toMatchObject({ before_id: undefined });
});

test('actor and action filters work over the loaded entries, labelled so; details sit behind one disclosure', async () => {
    const sent = openLog();
    await screen.findByRole('list', { name: 'Audit events' });
    const loads = sent.length;
    const entries = () =>
        within(screen.getByRole('list', { name: 'Audit events' })).getAllByRole('listitem');
    expect(
        screen.getByText(
            `Showing ${AUDIT_PAGE_SIZE} of the ${AUDIT_PAGE_SIZE} loaded entries in this list`,
            {
                exact: false,
            },
        ),
    ).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText('Actor, in this list'), 'Automatic');
    expect(entries()).toHaveLength(1);
    expect(entries()[0]).toHaveTextContent('Marked in progress automatically');
    await userEvent.selectOptions(screen.getByLabelText('Actor, in this list'), '');

    await userEvent.selectOptions(screen.getByLabelText('Action, in this list'), 'stock_changed');
    expect(entries()).toHaveLength(1);
    expect(
        screen.getByText(/^Showing 1 of the 50 loaded entries in this list/),
    ).toBeInTheDocument();
    expect(sent).toHaveLength(loads); // no new request: the loaded rows only

    // The raw fields, behind the entry's one disclosure
    const [stock] = entries();
    expect(within(stock).getAllByRole('group')).toHaveLength(1);
    const details = within(stock).getByText('Details').closest('details')!;
    expect(details).not.toHaveAttribute('open');
    expect(within(details).getByText('reason').nextElementSibling).toHaveTextContent('truck');
});

test('an empty log says what it will record, with no filters over nothing', async () => {
    signInAs('admin');
    fakeApi(() => ({ status: 200, data: [] }));
    render(
        <MemoryRouter>
            <AdminAudit />
        </MemoryRouter>,
    );
    expect(
        await screen.findByText(/Nothing recorded yet\. Dispatches, status changes/),
    ).toBeTruthy();
    expect(screen.queryByLabelText('Actor, in this list')).not.toBeInTheDocument();
    expect(screen.queryByText(/loaded entries in this list/)).not.toBeInTheDocument();
    expect(screen.getByLabelText('Show')).toBeInTheDocument(); // still asks the API for one kind
});
