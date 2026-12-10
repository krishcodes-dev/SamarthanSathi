import { expect, test } from 'vitest';
import type { RequestStatus } from '../api/client';
import { duplicateCandidates, isOpen } from './lifecycle';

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
