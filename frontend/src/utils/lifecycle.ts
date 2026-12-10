import type { RequestStatus } from '../api/client';

// The states that take dispatches and matches: DISPATCHABLE in backend/app/services/lifecycle.py.
// Only the dashboard's Find Resources and the duplicate picker use it; which actions a request
// offers comes from the server's allowed_actions.
const OPEN: readonly RequestStatus[] = ['new', 'in_progress'];

export function isOpen(status: RequestStatus): boolean {
    return OPEN.includes(status);
}

/** Requests that can be the original of a duplicate: open, not this one, not a duplicate. */
export function duplicateCandidates<T extends { id: string; status: RequestStatus }>(
    queue: T[],
    requestId: string,
): T[] {
    return queue.filter((r) => r.id !== requestId && isOpen(r.status));
}
