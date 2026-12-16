import { expect, test } from 'vitest';
import type { AuditEvent } from '../api/client';
import { describeEvents, REMOVED_ACCOUNT } from './events';

let nextId = 100;
function event(action: string, before: object, after: object): AuditEvent {
    nextId -= 1; // newest first, as the API returns them
    return {
        id: nextId,
        occurred_at: '2026-12-11T10:00:00Z',
        actor: null,
        action,
        changes: { before, after },
    };
}

const RESOURCE = 'r-1';

test('a timeline reads in plain words, newest first', () => {
    nextId = 100;
    const events = [
        event('status_changed', { status: 'fulfilled' }, { status: 'closed', automatic: false }),
        event(
            'status_changed',
            { status: 'in_progress' },
            {
                status: 'fulfilled',
                automatic: true,
                cause: 'quantity_correction',
                cause_event_id: 97,
            },
        ),
        event(
            'quantity_corrected',
            { requested_quantity: 40 },
            { requested_quantity: 20, reason: 'caller rang back' },
        ),
        event(
            'status_changed',
            { status: 'in_progress' },
            { status: 'fulfilled', automatic: true, cause: 'dispatch', cause_event_id: 95 },
        ),
        event(
            'dispatched',
            { fulfilled_quantity: 0 },
            { fulfilled_quantity: 15, quantity: 15, resource_id: RESOURCE },
        ),
        event(
            'status_changed',
            { status: 'new' },
            { status: 'in_progress', automatic: true, cause: 'dispatch', cause_event_id: 93 },
        ),
        event(
            'dispatched',
            { fulfilled_quantity: 0 },
            { fulfilled_quantity: 1, quantity: 1, resource_id: 'unknown' },
        ),
    ];
    expect(describeEvents(events, { [RESOURCE]: 'Lilavati Hospital' }).map((e) => e.text)).toEqual([
        'Closed',
        'Marked fulfilled automatically after the quantity correction',
        'Quantity corrected from 40 to 20: caller rang back',
        'Marked fulfilled automatically after a dispatch',
        'Dispatched 15 units from Lilavati Hospital',
        'Marked in progress automatically after the first dispatch',
        'Dispatched 1 unit',
    ]);
});

test('an automatic change recorded before causes were saved names no cause', () => {
    nextId = 100;
    const events = [
        event(
            'status_changed',
            { status: 'in_progress' },
            { status: 'fulfilled', automatic: true },
        ),
        // The event before it was a correction, but without a recorded cause nothing is guessed.
        event('quantity_corrected', { requested_quantity: 40 }, { requested_quantity: 20 }),
        event('status_changed', { status: 'new' }, { status: 'in_progress', automatic: true }),
    ];
    expect(describeEvents(events).map((e) => e.text)).toEqual([
        'Marked fulfilled automatically',
        'Quantity corrected from 40 to 20',
        'Marked in progress automatically',
    ]);
});

test('manual changes name their reason, and a duplicate links to its original', () => {
    nextId = 100;
    const [cancelled, duplicate, fulfilled, quantity] = describeEvents([
        event(
            'status_changed',
            { status: 'new' },
            { status: 'cancelled', automatic: false, reason: 'prank call' },
        ),
        event(
            'status_changed',
            { status: 'new' },
            { status: 'duplicate', automatic: false, duplicate_of: 'abc' },
        ),
        event(
            'status_changed',
            { status: 'in_progress' },
            { status: 'fulfilled', automatic: false },
        ),
        event('quantity_corrected', { requested_quantity: null }, { requested_quantity: 6 }),
    ]);
    expect(cancelled.text).toBe('Cancelled: prank call');
    expect(duplicate).toMatchObject({
        text: 'Marked as a duplicate of another request',
        linkTo: 'abc',
    });
    expect(fulfilled.text).toBe('Marked fulfilled');
    expect(quantity.text).toBe('Quantity set to 6 (it was unknown)');
});

// ----- every action, and who did it -----

const by = (actor: string | null, actor_email: string | null = null) => ({ actor, actor_email });

test.each([
    ['dispatched', {}, { quantity: 1, resource_id: RESOURCE }, 'Dispatched 1 unit'],
    [
        'quantity_corrected',
        { requested_quantity: null },
        { requested_quantity: 5 },
        'Quantity set to 5 (it was unknown)',
    ],
    [
        'status_changed',
        { status: 'new' },
        { status: 'cancelled', reason: 'prank' },
        'Cancelled: prank',
    ],
    [
        'resource_created',
        {},
        { resource_type: 'water', location_name: 'Dadar', quantity_available: 12 },
        'Added: water at Dadar, with 12 units',
    ],
    [
        'resource_updated',
        { location_name: 'Dadar', latitude: 19.01, longitude: 72.84 },
        { location_name: 'Dadar East', latitude: 19.02, longitude: 72.85 },
        'Edited the place name (Dadar → Dadar East), the coordinates',
    ],
    ['resource_updated', { provider_id: 'p-1' }, { provider_id: 'p-2' }, 'Edited the provider'],
    [
        'stock_changed',
        { quantity_available: 3 },
        { quantity_available: 8, change: 5, reason: 'truck arrived' },
        'Stock 3 → 8 units (+5): truck arrived',
    ],
    [
        'stock_changed',
        { quantity_available: 8 },
        { quantity_available: 6, change: -2, reason: 'spoiled' },
        'Stock 8 → 6 units (−2): spoiled',
    ],
    [
        'resource_archived',
        { archived_at: null },
        { archived_at: '2026-12-11T10:00:00Z' },
        'Archived: not matched or dispatched until restored',
    ],
    [
        'resource_restored',
        { archived_at: '2026-12-11T10:00:00Z' },
        { archived_at: null },
        'Restored',
    ],
    ['provider_created', {}, { name: 'KEM Hospital' }, 'Provider added: KEM Hospital'],
    [
        'provider_renamed',
        { name: 'KEM' },
        { name: 'KEM Hospital' },
        'Renamed from KEM to KEM Hospital',
    ],
])('%s reads in plain words', (action, before, after, text) => {
    expect(describeEvents([event(action, before, after)])[0].text).toBe(text);
});

test('a manual change names who did it; an automatic one names its cause instead', () => {
    const [manual, gone, automatic, nobody] = describeEvents([
        {
            ...event('stock_changed', {}, { change: 1, quantity_available: 1 }),
            ...by('u-1', 'a@x.demo'),
        },
        { ...event('provider_created', {}, { name: 'KEM' }), ...by('u-gone') },
        {
            ...event(
                'status_changed',
                {},
                { status: 'in_progress', automatic: true, cause: 'dispatch' },
            ),
            ...by('u-1', 'a@x.demo'),
        },
        event('status_changed', {}, { status: 'cancelled', reason: 'x' }),
    ]);
    expect(manual.actor).toBe('a@x.demo');
    expect(gone.actor).toBe(REMOVED_ACCOUNT);
    expect(automatic.actor).toBeUndefined();
    expect(automatic.text).toBe('Marked in progress automatically after the first dispatch');
    expect(nobody.actor).toBeUndefined();
});
