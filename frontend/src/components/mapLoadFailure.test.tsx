// A tab opened before a deploy asks for a map chunk that is gone. Each map stays inside its box
// with a way to reload, and the rest of the page keeps working.
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test, vi } from 'vitest';
import { fakeApi, type Sent } from '../test/fakeApi';
import { asRequest, crisisRequest, queueItem, resource } from '../test/data';
import Resources from '../pages/Resources';
import MatchesMap, { SentFromMap } from './MatchesMap';
import QueueMap from './QueueMap';

vi.mock('./LeafletMap', () => {
    throw new Error('Unable to preload CSS for /assets/LeafletMap-old.css');
});

const RESOURCES = [resource()];
const serveResources = () =>
    fakeApi((req: Sent) =>
        req.url.includes('/resources')
            ? { status: 200, data: RESOURCES }
            : { status: 200, data: {} },
    );
const placed = queueItem({ location: 'Bandra', latitude: 19.05, longitude: 72.84 }, { id: 'a' });

async function failsInside(region: RegExp) {
    const box = await screen.findByRole('region', { name: region });
    expect(await within(box).findByRole('alert')).toHaveTextContent(/map couldn't load/);
    expect(within(box).getByRole('button', { name: 'Reload the page' })).toBeInTheDocument();
    expect(within(box).queryByText('Loading the map…')).toBeNull();
}

test('the queue map', async () => {
    serveResources();
    render(
        <QueueMap
            rows={[placed]}
            selectedId={null}
            heldIds={[]}
            onSelect={vi.fn()}
            onOpen={vi.fn()}
        />,
    );
    await failsInside(/Map of the queue/);
    expect(screen.getByRole('button', { name: 'Fit to pins' })).toBeInTheDocument();
});

test("a request's matches map", async () => {
    serveResources();
    render(<MatchesMap request={asRequest(placed)} matches={[]} />);
    await failsInside(/its top matches/);
    expect(screen.getByText(/Straight-line/)).toBeInTheDocument();
});

test('the sent-from map', async () => {
    serveResources();
    const request = crisisRequest({
        status: 'fulfilled',
        extraction: { need_type: 'medical', location: 'Bandra', latitude: 19.05, longitude: 72.84 },
    });
    const dispatch = {
        dispatch_id: 'd-1',
        dispatched_at: '2026-12-11T10:00:00Z',
        quantity_dispatched: 1,
        resource_id: RESOURCES[0].id,
        resource_provider: 'x',
    };
    render(<SentFromMap request={request} dispatches={[dispatch]} />);
    await failsInside(/where it was sent from/);
    expect(screen.getByText(/Sent from/)).toBeInTheDocument();
});

test('the resources map', async () => {
    serveResources();
    render(
        <MemoryRouter initialEntries={['/resources?view=map']}>
            <Resources />
        </MemoryRouter>,
    );
    await failsInside(/Map of the resources/);
    expect(screen.getByRole('button', { name: 'List' })).toBeInTheDocument();
});
