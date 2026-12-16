import type { AuditEvent, RequestStatus } from '../api/client';
import { statusStyle } from './status';

export type TimelineEntry = {
    id: number;
    at: string;
    text: string;
    /** A request this entry points at (the original of a duplicate). */
    linkTo?: string;
    /** Who did it, on a manual change; an automatic one names its cause in `text` instead. */
    actor?: string;
};

/** Shown for an event whose user no longer exists. */
export const REMOVED_ACCOUNT = 'a removed account';

type Changes = { before?: Record<string, unknown>; after?: Record<string, unknown> };

const units = (n: unknown) => `${n} unit${n === 1 ? '' : 's'}`;
const withReason = (text: string, reason: unknown) => (reason ? `${text}: ${reason}` : text);
// A signed change, with a real minus sign: "+5", "−2".
const signed = (n: number) => (n < 0 ? `−${-n}` : `+${n}`);

/** Who did it: their email, or a note that the account is gone; nothing for a public caller. */
export function actorOf(event: AuditEvent): string | undefined {
    if (event.actor_email) return event.actor_email;
    return event.actor ? REMOVED_ACCOUNT : undefined;
}

/** A status change the system made after a dispatch or a quantity correction. */
export function isAutomatic(event: AuditEvent): boolean {
    return (
        event.action === 'status_changed' && Boolean((event.changes as Changes).after?.automatic)
    );
}

// What a resource edit can change (resource_updated), in words.
const EDITED: Record<string, string> = {
    provider_id: 'the provider',
    latitude: 'the coordinates',
    longitude: 'the coordinates',
};
/**
 * Audit events (newest first, as the API returns them) in plain words: a request's, a
 * resource's, a provider's, or the audit log's mix. `providers` maps a resource id to a name for
 * it (the provider's, from a dispatch history, or the audit log's resource label).
 */
export function describeEvents(
    events: AuditEvent[],
    providers: Record<string, string> = {},
): TimelineEntry[] {
    return events.map((event) => {
        const automatic = isAutomatic(event);
        return {
            id: event.id,
            at: event.occurred_at,
            ...describe(event, providers),
            ...(automatic ? {} : { actor: actorOf(event) }),
        };
    });
}

function describe(
    event: AuditEvent,
    providers: Record<string, string>,
): Pick<TimelineEntry, 'text' | 'linkTo'> {
    const { before = {}, after = {} } = event.changes as Changes;
    switch (event.action) {
        case 'dispatched': {
            const from = providers[String(after.resource_id)];
            return { text: `Dispatched ${units(after.quantity)}${from ? ` from ${from}` : ''}` };
        }
        case 'quantity_corrected': {
            const was = before.requested_quantity;
            const text =
                was == null
                    ? `Quantity set to ${after.requested_quantity} (it was unknown)`
                    : `Quantity corrected from ${was} to ${after.requested_quantity}`;
            return { text: withReason(text, after.reason) };
        }
        case 'status_changed':
            return describeStatus(after);
        case 'resource_created':
            return {
                text: `Added: ${after.resource_type} at ${after.location_name}, with ${units(after.quantity_available)}`,
            };
        case 'resource_updated': {
            const what = Object.keys(after).map((k) =>
                k === 'location_name'
                    ? `the place name (${before.location_name} → ${after.location_name})`
                    : (EDITED[k] ?? k),
            );
            return { text: `Edited ${[...new Set(what)].join(', ')}` };
        }
        case 'stock_changed': {
            // From what to what, then the change: "Stock 3 → 8 units (+5): truck arrived"
            const now = Number(after.quantity_available);
            const change = Number(after.change);
            return {
                text: withReason(
                    `Stock ${now - change} → ${units(now)} (${signed(change)})`,
                    after.reason,
                ),
            };
        }
        case 'resource_archived':
            return { text: 'Archived: not matched or dispatched until restored' };
        case 'resource_restored':
            return { text: 'Restored' };
        case 'provider_created':
            return { text: `Provider added: ${after.name}` };
        case 'provider_renamed':
            return { text: `Renamed from ${before.name} to ${after.name}` };
        default:
            return { text: event.action.replace(/_/g, ' ') };
    }
}

function describeStatus(after: Record<string, unknown>): Pick<TimelineEntry, 'text' | 'linkTo'> {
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
        return { text: `Marked ${label(status)} automatically${cause}` };
    }
    if (status === 'duplicate') {
        return {
            text: 'Marked as a duplicate of another request',
            linkTo: after.duplicate_of as string,
        };
    }
    if (status === 'cancelled') return { text: withReason('Cancelled', after.reason) };
    if (status === 'closed') return { text: withReason('Closed', after.reason) };
    return { text: withReason(`Marked ${label(status)}`, after.reason) };
}

function label(status: RequestStatus): string {
    return statusStyle(status).label.toLowerCase();
}
