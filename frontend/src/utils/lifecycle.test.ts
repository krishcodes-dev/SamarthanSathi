import { describe, expect, test } from 'vitest';
import type { RequestStatus } from '../api/client';
import { availableActions, duplicateCandidates, isOpen } from './lifecycle';

describe('availableActions follows the transition table', () => {
    test.each<[RequestStatus, number | null, string[]]>([
        ['new', 5, ['correct_quantity', 'cancel', 'duplicate']],
        ['new', null, ['correct_quantity', 'cancel', 'duplicate']], // never fulfilled from new
        ['in_progress', 5, ['correct_quantity', 'cancel', 'duplicate']], // dispatches decide
        ['in_progress', null, ['correct_quantity', 'mark_fulfilled', 'cancel', 'duplicate']],
        ['fulfilled', 5, ['close']],
        ['fulfilled', null, ['close']],
        ['closed', 5, []],
        ['cancelled', null, []],
        ['duplicate', 5, []],
    ])('%s with requested %s', (status, requested, expected) => {
        expect(availableActions({ status, requested_quantity: requested })).toEqual(expected);
    });

    test('only new and in progress are open', () => {
        const all: RequestStatus[] = [
            'new',
            'in_progress',
            'fulfilled',
            'closed',
            'cancelled',
            'duplicate',
        ];
        expect(all.filter(isOpen)).toEqual(['new', 'in_progress']);
    });
});

test('the duplicate picker offers only other open requests', () => {
    const queue = [
        { id: 'this', status: 'new' as const },
        { id: 'open', status: 'new' as const },
        { id: 'moving', status: 'in_progress' as const },
        { id: 'dup', status: 'duplicate' as const },
        { id: 'done', status: 'fulfilled' as const },
        { id: 'closed', status: 'closed' as const },
    ];
    expect(duplicateCandidates(queue, 'this').map((r) => r.id)).toEqual(['open', 'moving']);
});
