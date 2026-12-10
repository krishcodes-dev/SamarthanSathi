import type { CrisisRequest, RequestStatus } from '../api/client';

export type Action = 'correct_quantity' | 'mark_fulfilled' | 'close' | 'cancel' | 'duplicate';

// The states that take dispatches, corrections, a cancel or a duplicate mark
// (DISPATCHABLE in backend/app/services/lifecycle.py).
const OPEN: readonly RequestStatus[] = ['new', 'in_progress'];

export function isOpen(status: RequestStatus): boolean {
    return OPEN.includes(status);
}

/**
 * The dispatcher's actions the transition table allows in this state (docs/api.md, "Request
 * lifecycle"). The server checks again; this only decides which buttons to show.
 */
export function availableActions(
    request: Pick<CrisisRequest, 'status' | 'requested_quantity'>,
): Action[] {
    switch (request.status) {
        case 'new':
            return ['correct_quantity', 'cancel', 'duplicate'];
        case 'in_progress':
            // By hand only when nobody knows how many are needed; otherwise dispatches decide.
            return request.requested_quantity == null
                ? ['correct_quantity', 'mark_fulfilled', 'cancel', 'duplicate']
                : ['correct_quantity', 'cancel', 'duplicate'];
        case 'fulfilled':
            return ['close'];
        default:
            return []; // closed, cancelled, duplicate: final
    }
}

/** Requests that can be the original of a duplicate: open, not this one, not a duplicate. */
export function duplicateCandidates<T extends { id: string; status: RequestStatus }>(
    queue: T[],
    requestId: string,
): T[] {
    return queue.filter((r) => r.id !== requestId && isOpen(r.status));
}
