import type { AuditEvent, RequestStatus } from '../api/client';
import { statusStyle } from './status';

export type TimelineEntry = {
    id: number;
    at: string;
    text: string;
    /** A request this entry points at (the original of a duplicate). */
    linkTo?: string;
};

type Changes = { before?: Record<string, unknown>; after?: Record<string, unknown> };

const units = (n: unknown) => `${n} unit${n === 1 ? '' : 's'}`;
const withReason = (text: string, reason: unknown) => (reason ? `${text}: ${reason}` : text);

/**
 * The audit events of one request (newest first, as the API returns them) in plain words.
 * `providers` maps a resource id to its provider's name, from the dispatch history.
 */
export function describeEvents(
    events: AuditEvent[],
    providers: Record<string, string> = {},
): TimelineEntry[] {
    return events.map((event) => {
        const { before = {}, after = {} } = event.changes as Changes;
        const entry = { id: event.id, at: event.occurred_at };

        if (event.action === 'dispatched') {
            const from = providers[String(after.resource_id)];
            return {
                ...entry,
                text: `Dispatched ${units(after.quantity)}${from ? ` from ${from}` : ''}`,
            };
        }
        if (event.action === 'quantity_corrected') {
            const was = before.requested_quantity;
            const text =
                was == null
                    ? `Quantity set to ${after.requested_quantity} (it was unknown)`
                    : `Quantity corrected from ${was} to ${after.requested_quantity}`;
            return { ...entry, text: withReason(text, after.reason) };
        }
        if (event.action === 'status_changed') {
            const status = after.status as RequestStatus;
            if (after.automatic) {
                // The cause is recorded since Phase 6C; an older event says only "automatically".
                const cause =
                    after.cause === 'quantity_correction'
                        ? ' after the quantity correction'
                        : after.cause !== 'dispatch'
                          ? ''
                          : status === 'in_progress'
                            ? ' after the first dispatch'
                            : ' after a dispatch';
                return { ...entry, text: `Marked ${label(status)} automatically${cause}` };
            }
            if (status === 'duplicate') {
                return {
                    ...entry,
                    text: 'Marked as a duplicate of another request',
                    linkTo: after.duplicate_of as string,
                };
            }
            if (status === 'cancelled')
                return { ...entry, text: withReason('Cancelled', after.reason) };
            if (status === 'closed') return { ...entry, text: withReason('Closed', after.reason) };
            return { ...entry, text: withReason(`Marked ${label(status)}`, after.reason) };
        }
        return { ...entry, text: event.action.replace(/_/g, ' ') };
    });
}

function label(status: RequestStatus): string {
    return statusStyle(status).label.toLowerCase();
}
