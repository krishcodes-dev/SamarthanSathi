import { expect, test } from 'vitest';
import type { AuditEvent } from '../api/client';
import { describeEvents } from './events';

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
            { status: 'fulfilled', automatic: true },
        ),
        event(
            'quantity_corrected',
            { requested_quantity: 40 },
            { requested_quantity: 20, reason: 'caller rang back' },
        ),
        event(
            'status_changed',
            { status: 'in_progress' },
            { status: 'fulfilled', automatic: true },
        ),
        event(
            'dispatched',
            { fulfilled_quantity: 0 },
            { fulfilled_quantity: 15, quantity: 15, resource_id: RESOURCE },
        ),
        event('status_changed', { status: 'new' }, { status: 'in_progress', automatic: true }),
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
