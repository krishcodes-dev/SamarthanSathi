import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import type { Provider, Resource } from '../../api/client';
import type { Role } from '../../api/client';
import { fakeApi, type Sent } from '../../test/fakeApi';
import { signInAs } from '../../test/data';
import AdminProviders from './AdminProviders';
import Resources from '../Resources';
import { ADMIN_NOTE } from '../../components/AppShell';

const SION: Provider = { id: 'p-1', name: 'Sion Hospital', created_at: '2026-12-11T10:00:00Z' };
const resource = (overrides: Partial<Resource> = {}): Resource => ({
    id: 'r-1',
    provider_id: SION.id,
    provider_name: SION.name,
    resource_type: 'medical',
    quantity_available: 5,
    location_name: 'Sion',
    latitude: 19.0357,
    longitude: 72.8611,
    availability: 'available',
    archived_at: null,
    created_at: '2026-12-11T10:00:00Z',
    last_updated: '2026-12-11T10:00:00Z',
    ...overrides,
});
const path = (s: Sent) => `${s.method} ${s.url.replace(/^.*\/api\/v1/, '')}`;

function serveAdmin(
    list: Resource[],
    act: (s: Sent) => { status: number; data: unknown } | void = () => {},
) {
    return fakeApi((s) => {
        const answer = act(s);
        if (answer) return answer;
        if (path(s) === 'GET /resources') return { status: 200, data: list };
        if (path(s) === 'GET /providers') return { status: 200, data: [SION] };
        return { status: 200, data: resource() };
    });
}

function renderPage(page: 'resources' | 'providers', role: Role = 'admin') {
    signInAs(role);
    render(
        <MemoryRouter>{page === 'resources' ? <Resources /> : <AdminProviders />}</MemoryRouter>,
    );
}

test('the resource list shows provider, place, stock and availability, behind the open-demo note', async () => {
    const sent = serveAdmin([
        resource(),
        resource({ id: 'r-2', quantity_available: 0, availability: 'out_of_stock' }),
    ]);
    renderPage('resources');
    expect(screen.getByRole('note')).toHaveTextContent(ADMIN_NOTE);
    expect(await screen.findByText('5 units')).toBeInTheDocument();
    expect(screen.getAllByText('Sion Hospital')).toHaveLength(2);
    expect(screen.getByText('Available')).toBeInTheDocument();
    expect(screen.getByText('Out of stock')).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText('Type'), 'food');
    await userEvent.click(screen.getByLabelText('Show archived'));
    await waitFor(() =>
        expect(sent.filter((s) => path(s) === 'GET /resources').at(-1)?.params).toMatchObject({
            resource_type: 'food',
            include_archived: true,
        }),
    );
});

test('stock moves by "+ add / − remove" with a required reason, never "set to"', async () => {
    const sent = serveAdmin([resource()]);
    renderPage('resources');
    await userEvent.click(await screen.findByRole('button', { name: 'Change stock' }));
    expect(screen.getByRole('dialog', { name: 'Change the stock of Sion Hospital at Sion' }));
    expect(screen.getByLabelText('+ Add')).toBeChecked();
    expect(screen.getByLabelText('− Remove')).toBeInTheDocument();
    expect(screen.queryByLabelText(/set/i)).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText('Units to add'), '7');
    // The result, before anything is sent
    expect(screen.getByTestId('stock-preview')).toHaveTextContent(/In stock:\s*5\s*becomes\s*12\b/);
    await userEvent.click(screen.getByRole('button', { name: 'Add units' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Give a reason.');
    expect(sent.some((s) => s.url.endsWith('/stock'))).toBe(false);

    await userEvent.click(screen.getByLabelText('− Remove'));
    await userEvent.type(screen.getByLabelText('Reason (required)'), 'spoiled');
    await userEvent.click(screen.getByRole('button', { name: 'Remove units' }));
    expect(screen.getByRole('alert')).toHaveTextContent('There are only 5 units to remove.');

    await userEvent.clear(screen.getByLabelText('Units to remove'));
    await userEvent.type(screen.getByLabelText('Units to remove'), '2');
    await userEvent.click(screen.getByRole('button', { name: 'Remove units' }));
    await waitFor(() =>
        expect(sent.find((s) => s.url.endsWith('/stock'))?.body).toEqual({
            change: -2,
            reason: 'spoiled',
        }),
    );
});

test('a new resource must be inside the Mumbai region; the API refusal is shown too', async () => {
    const sent = serveAdmin([], (s) =>
        path(s) === 'POST /resources'
            ? { status: 422, data: { detail: 'provider_id: provider p-1 not found' } }
            : undefined,
    );
    renderPage('resources');
    await userEvent.click(await screen.findByRole('button', { name: 'Add a resource' }));
    await userEvent.selectOptions(screen.getByLabelText('Provider'), SION.id);
    await userEvent.type(screen.getByLabelText('Place name'), 'Pune depot');
    await userEvent.type(screen.getByLabelText('Latitude'), '18.5204');
    await userEvent.type(screen.getByLabelText('Longitude'), '73.8567');
    await userEvent.click(screen.getByRole('button', { name: 'Add resource' }));
    expect(screen.getByRole('alert')).toHaveTextContent('outside the Mumbai service region');
    expect(sent.some((s) => path(s) === 'POST /resources')).toBe(false);

    await userEvent.clear(screen.getByLabelText('Latitude'));
    await userEvent.type(screen.getByLabelText('Latitude'), '19.0357');
    await userEvent.clear(screen.getByLabelText('Longitude'));
    await userEvent.type(screen.getByLabelText('Longitude'), '72.8611');
    await userEvent.click(screen.getByRole('button', { name: 'Add resource' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
        "Couldn't add the resource: provider_id: provider p-1 not found",
    );
    expect(sent.find((s) => path(s) === 'POST /resources')?.body).toEqual({
        provider_id: SION.id,
        resource_type: 'medical',
        quantity_available: 0,
        location_name: 'Pune depot',
        latitude: 19.0357,
        longitude: 72.8611,
    });
});

test('archive asks first; an archived resource offers Restore', async () => {
    const sent = serveAdmin([resource(), resource({ id: 'r-2', availability: 'archived' })]);
    renderPage('resources');
    await userEvent.click(await screen.findByRole('button', { name: 'Archive' }));
    const dialog = screen.getByRole('dialog', { name: 'Archive Sion Hospital at Sion?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Keep it' }));
    expect(sent.some((s) => s.url.endsWith('/archive'))).toBe(false);

    await userEvent.click(screen.getByRole('button', { name: 'Archive' }));
    await userEvent.click(
        within(screen.getByRole('dialog')).getByRole('button', { name: 'Archive' }),
    );
    await waitFor(() =>
        expect(sent.some((s) => path(s) === 'POST /resources/r-1/archive')).toBe(true),
    );

    await userEvent.click(screen.getByRole('button', { name: 'Restore' }));
    await waitFor(() =>
        expect(sent.some((s) => path(s) === 'POST /resources/r-2/restore')).toBe(true),
    );
});

test('provider names are trimmed, and a clash shows the API message', async () => {
    const sent = fakeApi((s) => {
        if (path(s) === 'GET /providers') return { status: 200, data: [SION] };
        if (path(s) === 'POST /providers')
            return {
                status: 409,
                data: {
                    detail: "A provider named 'sion hospital' already exists (names are compared ignoring case)",
                },
            };
        return { status: 200, data: { ...SION, name: 'Sion ER' } };
    });
    renderPage('providers');
    await screen.findByRole('button', { name: 'Rename Sion Hospital' });
    await userEvent.click(screen.getByRole('button', { name: 'Add provider' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a provider name.');

    await userEvent.type(screen.getByLabelText('Name'), '  sion hospital  ');
    await userEvent.click(screen.getByRole('button', { name: 'Add provider' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('already exists');
    expect(sent.find((s) => path(s) === 'POST /providers')?.body).toEqual({
        name: 'sion hospital',
    });

    await userEvent.click(screen.getByRole('button', { name: 'Rename Sion Hospital' }));
    const field = screen.getByLabelText('New name for Sion Hospital');
    await userEvent.clear(field);
    await userEvent.type(field, ' Sion ER ');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
        expect(sent.find((s) => path(s) === 'PATCH /providers/p-1')?.body).toEqual({
            name: 'Sion ER',
        }),
    );
});

// ----- by role: the server decides, the screen matches it -----

test('as a dispatcher the resource list has no write control and no admin note', async () => {
    serveAdmin([resource(), resource({ id: 'r-2', availability: 'archived' })]);
    renderPage('resources', 'dispatcher');
    expect(await screen.findAllByText('5 units')).toHaveLength(2);
    for (const name of ['Add a resource', 'Change stock', 'Edit', 'Archive', 'Restore']) {
        expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
    expect(screen.queryByText(ADMIN_NOTE)).not.toBeInTheDocument();
});

test('as an admin every row has its controls, and each row links to its page', async () => {
    const sent = serveAdmin([resource(), resource({ id: 'r-2', availability: 'archived' })]);
    renderPage('resources');
    await screen.findAllByText('5 units');
    expect(screen.getByRole('button', { name: 'Add a resource' })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Change stock' })).toHaveLength(2);
    expect(screen.getByRole('button', { name: 'Restore' })).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Sion Hospital' })[1]).toHaveAttribute(
        'href',
        '/resources/r-2',
    );
    // The providers fill the admin's forms; a dispatcher's page never asks for them.
    expect(sent.some((s) => path(s) === 'GET /providers')).toBe(true);
});
