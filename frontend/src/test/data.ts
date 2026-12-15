import {
    setAccessToken,
    type CrisisRequest,
    type DispatchResult,
    type QueueItem,
    type RequestMatches,
    type RequestStatus,
    type Resource,
    type ResourceMatch,
    type Role,
    type Session,
    type User,
} from '../api/client';
import useSession from '../store/useSession';
import { isOpen } from '../utils/lifecycle';
import type { Reply, Sent } from './fakeApi';

export const REQUEST_ID = '11111111-1111-1111-1111-111111111111';
export const RESOURCE_ID = '22222222-2222-2222-2222-222222222222';
export const REFERENCE_CODE = 'K7M2-9QXA';

// The extraction's quantity becomes the requested quantity, as submit stores it.
export function queueItem(
    extraction: Record<string, unknown> = {},
    overrides: Partial<QueueItem> = {},
): QueueItem {
    const requested = (extraction.quantity as number | null | undefined) ?? null;
    return {
        id: REQUEST_ID,
        reference_code: REFERENCE_CODE,
        channel: 'web',
        raw_text: 'Medical emergency at Bandra Station',
        created_at: '2026-12-09T10:00:00Z',
        status: 'new',
        requested_quantity: requested,
        fulfilled_quantity: 0,
        remaining_quantity: requested,
        urgency_score: 90,
        urgency_level: 'U1 - Critical',
        need_type: 'medical',
        extraction: { need_type: 'medical', location: 'Bandra Station', ...extraction },
        urgency_analysis: { score: 90, level: 'U1 - Critical', reasoning: [], confidence: 1 },
        ...overrides,
    };
}

// The matches response: the request's quantities and its matches.
export function matches(found: ResourceMatch[], remaining: number | null = null): RequestMatches {
    return {
        requested_quantity: remaining,
        fulfilled_quantity: 0,
        remaining_quantity: remaining,
        matches: found,
    };
}

// A dispatch response; the request is fulfilled when `status` says so.
export function dispatched(
    quantity: number,
    status: RequestStatus = 'in_progress',
): DispatchResult {
    return {
        dispatch_id: '33333333-3333-3333-3333-333333333333',
        request_id: REQUEST_ID,
        resource_id: RESOURCE_ID,
        quantity_dispatched: quantity,
        resource_provider: 'Lilavati Hospital',
        dispatched_at: '2026-12-09T10:01:00Z',
        message: `Dispatched ${quantity} units from Lilavati Hospital`,
        request_status: status,
        fulfilled_quantity: quantity,
    };
}

export function match(quantityAvailable = 5): ResourceMatch {
    return {
        resource_id: RESOURCE_ID,
        provider_id: '00000000-0000-4000-8000-0000000000a1',
        provider_name: 'Lilavati Hospital',
        availability: 'available',
        resource_type: 'medical',
        quantity_available: quantityAvailable,
        location_name: 'Bandra West',
        distance_km: 1.4,
        match_score: 0.94,
        is_partial_fulfillment: false,
        fulfillment_ratio: 1,
        reasoning: [],
    };
}

// One request as GET /requests/{id} returns it.
export function crisisRequest(overrides: Partial<CrisisRequest> = {}): CrisisRequest {
    return {
        id: REQUEST_ID,
        reference_code: REFERENCE_CODE,
        channel: 'web',
        raw_text: 'Need 40 food packets at Dharavi',
        created_at: '2026-12-11T10:00:00Z',
        updated_at: '2026-12-11T10:00:00Z',
        status: 'new',
        allowed_actions: ['correct_quantity', 'cancel', 'duplicate'],
        status_reason: null,
        duplicate_of: null,
        requested_quantity: 40,
        fulfilled_quantity: 0,
        remaining_quantity: 40,
        extraction: { need_type: 'food', location: 'Dharavi', quantity: 40 },
        urgency_analysis: {
            score: 60,
            level: 'U3 - Moderate',
            reasoning: ['Food need: +20'],
            confidence: 0.9,
        },
        ...overrides,
    } as CrisisRequest;
}

// Hide the tab, then bring it back: the browser fires visibilitychange each time.
export function leaveAndReturn() {
    for (const state of ['hidden', 'visible'] as const) {
        Object.defineProperty(document, 'visibilityState', { configurable: true, value: state });
        document.dispatchEvent(new Event('visibilitychange'));
    }
}

export const USERS: Record<Role, User> = {
    admin: { id: 'u-admin', email: 'admin@samarthansathi.demo', role: 'admin' },
    dispatcher: { id: 'u-dispatcher', email: 'dispatcher@samarthansathi.demo', role: 'dispatcher' },
};

/** What /auth/login and /auth/refresh answer for a signed-in user. */
export function session(role: Role, token = `token-${role}`): Session {
    return { access_token: token, token_type: 'bearer', expires_in: 900, user: USERS[role] };
}

/** Sign in without the network, as a restored session would. */
export function signInAs(role: Role) {
    setAccessToken(`token-${role}`);
    useSession.setState({ status: 'signedIn', user: USERS[role] });
}

/** A resource as GET /resources/{id} answers. */
export function resource(overrides: Partial<Resource> = {}): Resource {
    return {
        id: RESOURCE_ID,
        provider_id: 'p-1',
        provider_name: 'Sion Hospital',
        resource_type: 'medical',
        quantity_available: 4,
        location_name: 'Sion',
        latitude: 19.0357,
        longitude: 72.8611,
        availability: 'available',
        archived_at: null,
        created_at: '2026-12-11T10:00:00Z',
        last_updated: '2026-12-11T10:00:00Z',
        ...overrides,
    };
}

/** A queue row as GET /requests/{id} would return that request (what the request panel loads). */
export function asRequest(item: QueueItem): CrisisRequest {
    return crisisRequest({
        id: item.id,
        reference_code: item.reference_code,
        channel: item.channel,
        raw_text: item.raw_text,
        created_at: item.created_at,
        status: item.status,
        requested_quantity: item.requested_quantity,
        fulfilled_quantity: item.fulfilled_quantity,
        remaining_quantity: item.remaining_quantity,
        extraction: item.extraction,
        urgency_analysis: item.urgency_analysis,
        allowed_actions: isOpen(item.status) ? ['correct_quantity', 'cancel', 'duplicate'] : [],
    });
}

/**
 * Wrap a fake server that answers the queue, so it also answers what the request panel loads:
 * GET /requests/{id} from the rows it served (with its dispatches and status changes applied, as
 * the real server would), and empty dispatches, events and messages. Anything else, and a request
 * it never served, goes to `reply`.
 */
export function withRequestPages(
    reply: (sent: Sent) => Reply | Promise<Reply>,
): (sent: Sent) => Promise<Reply> {
    const known = new Map<string, QueueItem>();
    // The panel can ask before the queue has loaded: the real server knows the request anyway.
    let queueServed!: () => void;
    const served = new Promise<void>((resolve) => (queueServed = resolve));
    return async (sent) => {
        const path = sent.url.replace(/^.*\/api\/v1/, '');
        const detail = path === '/requests/queue' ? null : /^\/requests\/([^/]+)$/.exec(path);
        if (sent.method === 'GET' && detail && known.has(detail[1]))
            return { status: 200, data: asRequest(known.get(detail[1])!) };
        if (sent.method === 'GET' && /^\/requests\/[^/]+\/(dispatches|events|messages)$/.test(path))
            return { status: 200, data: [] };
        const answer = await reply(sent);
        if (answer.status >= 400) return answer;
        if (sent.method === 'GET' && detail) {
            const id = detail[1];
            if ((answer.data as { id?: string })?.id === id) return answer; // the test's own
            // A catch-all fake answers every URL with the queue: find the request in it.
            const rows = Array.isArray(answer.data) ? (answer.data as QueueItem[]) : [];
            const item = rows.find((r) => r.id === id);
            if (item) known.set(id, item);
            else await served;
            const found = known.get(id);
            return found ? { status: 200, data: asRequest(found) } : { status: 404, data: {} };
        }
        if (path === '/requests/queue' && Array.isArray(answer.data)) {
            for (const item of answer.data as QueueItem[]) known.set(item.id, item);
            queueServed();
        }
        const dispatch = /^\/requests\/([^/]+)\/dispatch\//.exec(path);
        const item = dispatch && known.get(dispatch[1]);
        if (item) {
            const result = answer.data as DispatchResult;
            const fulfilled = item.fulfilled_quantity + result.quantity_dispatched;
            known.set(item.id, {
                ...item,
                status: result.request_status,
                fulfilled_quantity: fulfilled,
                remaining_quantity:
                    item.requested_quantity == null ? null : item.requested_quantity - fulfilled,
            });
        }
        const change = /^\/requests\/([^/]+)\/status$/.exec(path);
        const changed = change && known.get(change[1]);
        if (changed)
            known.set(changed.id, {
                ...changed,
                status: (sent.body as { status: RequestStatus }).status,
            });
        return answer;
    };
}
