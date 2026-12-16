import { create } from 'zustand';
import api, { type CrisisRequest, type QueueItem, type RequestMatches } from '../api/client';
import { playAlertSound } from '../utils/SoundManager';

type ByRequest<T> = Record<string, T>;
/** What a dispatcher has put in a feedback form so far: kept in the store, so the form keeps it
 * through anything that remounts it (a refetch, a resize across a breakpoint, another request
 * opened and this one opened again). */
export type FeedbackDraft = { extraction: number; matching: number; comment: string };
export const EMPTY_DRAFT: FeedbackDraft = { extraction: 0, matching: 0, comment: '' };
// checking: the first /health call is out. waking: it is slow or failing, so the free server is
// probably asleep and is being retried. offline: every retry failed.
export type BackendStatus = 'checking' | 'waking' | 'online' | 'offline';

// Render Free sleeps after 15 idle minutes and takes about a minute to wake (docs/deploy.md §9).
// A warm server answers /health in well under a second: slower than this, say it is waking.
export const WAKE_NOTICE_MS = 3_000;
// One /health try: Render holds a request while it wakes, so give each try a good share of that.
export const HEALTH_TIMEOUT_MS = 20_000;
// Pause between tries: a booting server can answer 502/503 at once, so don't hammer it.
export const HEALTH_RETRY_DELAY_MS = 5_000;
// 6 tries of up to 25 s: about 2.5 minutes, more than twice a normal wake, before giving up.
export const HEALTH_MAX_ATTEMPTS = 6;

// How long a row that arrived since the queue loaded wears its "Just in" chip.
export const JUST_IN_MS = 60_000;

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

type State = {
    requests: QueueItem[];
    resourceMatches: ByRequest<RequestMatches>;
    loading: { queue: boolean; matches: ByRequest<boolean> };
    error: { queue: string | null; matches: ByRequest<string | null> };
    backendStatus: BackendStatus;
    /** How many requests the last queue load brought that weren't there before: one polite
     * announcement per load ("2 new requests"), never one per event. */
    arrivals: number;
    /** When each of the last minute's arrivals came in (Date.now()), by id: its "Just in" chip. */
    arrivedAt: ByRequest<number>;
    /** When the queue last loaded (Date.now()), for "Updated 14:05"; null before the first. */
    queueLoadedAt: number | null;
    /** Requests with an open feedback form: a queue refresh keeps them, until it is sent or
     * dismissed. */
    held: string[];
    drafts: ByRequest<FeedbackDraft>;
    /** Open (on) or finish (off) a request's feedback form; finishing drops its draft. */
    hold: (requestId: string, on: boolean) => void;
    saveDraft: (requestId: string, draft: FeedbackDraft) => void;
    /** A request as just loaded in full: its row (a held one, kept after it left the queue,
     * especially) shows its current status and counts. */
    syncRow: (request: CrisisRequest) => void;
    fetchQueue: (limit?: number) => Promise<void>;
    fetchMatches: (requestId: string) => Promise<void>;
    connectBackend: () => Promise<boolean>;
};

const errorMessage = (err: unknown): string => (err as Error).message;

/**
 * The fresh queue, plus any held card whose request has left it (fulfilled, closed or cancelled
 * meanwhile), at its old place, so the feedback form on it isn't lost.
 */
export function keepHeld(previous: QueueItem[], fresh: QueueItem[], held: string[]): QueueItem[] {
    const ids = new Set(fresh.map((r) => r.id));
    const result = [...fresh];
    previous.forEach((r, i) => {
        if (held.includes(r.id) && !ids.has(r.id)) result.splice(Math.min(i, result.length), 0, r);
    });
    return result;
}

const useStore = create<State>((set, get) => ({
    // ===== STATE =====
    requests: [],
    resourceMatches: {}, // { requestId: { matches, requested/fulfilled/remaining_quantity } }

    loading: {
        queue: false,
        matches: {}, // { requestId: boolean }
    },

    error: {
        queue: null,
        matches: {}, // { requestId: string }
    },

    backendStatus: 'checking',
    arrivals: 0,
    arrivedAt: {},
    queueLoadedAt: null,
    held: [],
    drafts: {},

    // ===== ACTIONS =====

    hold: (requestId, on) =>
        set((state) => {
            if (on) return { held: [...new Set([...state.held, requestId])] };
            const drafts = { ...state.drafts };
            delete drafts[requestId];
            return { held: state.held.filter((id) => id !== requestId), drafts };
        }),

    saveDraft: (requestId, draft) =>
        set((state) => ({ drafts: { ...state.drafts, [requestId]: draft } })),

    syncRow: ({ id, status, requested_quantity, fulfilled_quantity, remaining_quantity }) =>
        set((state) => ({
            requests: state.requests.map((r) =>
                r.id === id
                    ? { ...r, status, requested_quantity, fulfilled_quantity, remaining_quantity }
                    : r,
            ),
        })),

    fetchQueue: async (limit = 50) => {
        set((state) => ({
            loading: { ...state.loading, queue: true },
            error: { ...state.error, queue: null },
        }));

        try {
            const previousRequests = get().requests;
            const data = await api.getQueue(limit);

            // New since the last load (none on the first): one sound and one announcement for
            // the whole batch.
            const known = new Set(previousRequests.map((r) => r.id));
            const fresh = previousRequests.length > 0 ? data.filter((r) => !known.has(r.id)) : [];
            if (fresh.length > 0) playAlertSound('default');

            const now = Date.now();
            set((state) => ({
                requests: keepHeld(state.requests, data, state.held),
                arrivals: fresh.length,
                // This batch's arrivals, and the last minute's earlier ones
                arrivedAt: Object.fromEntries([
                    ...Object.entries(state.arrivedAt).filter(([, at]) => now - at < JUST_IN_MS),
                    ...fresh.map((r) => [r.id, now] as const),
                ]),
                queueLoadedAt: now,
            }));
        } catch (err) {
            set((state) => ({
                error: { ...state.error, queue: errorMessage(err) },
            }));
        } finally {
            set((state) => ({
                loading: { ...state.loading, queue: false },
            }));
        }
    },

    fetchMatches: async (requestId) => {
        set((state) => ({
            loading: {
                ...state.loading,
                matches: { ...state.loading.matches, [requestId]: true },
            },
            error: {
                ...state.error,
                matches: { ...state.error.matches, [requestId]: null },
            },
        }));

        try {
            const data = await api.getResourceMatches(requestId);
            set((state) => ({
                resourceMatches: { ...state.resourceMatches, [requestId]: data },
            }));
        } catch (err) {
            set((state) => ({
                error: {
                    ...state.error,
                    matches: { ...state.error.matches, [requestId]: errorMessage(err) },
                },
            }));
        } finally {
            set((state) => ({
                loading: {
                    ...state.loading,
                    matches: { ...state.loading.matches, [requestId]: false },
                },
            }));
        }
    },

    // Retries /health while the server wakes; true once it answers.
    connectBackend: async () => {
        set({ backendStatus: 'checking' });
        const notice = setTimeout(() => {
            if (get().backendStatus === 'checking') set({ backendStatus: 'waking' });
        }, WAKE_NOTICE_MS);
        try {
            for (let attempt = 1; attempt <= HEALTH_MAX_ATTEMPTS; attempt++) {
                try {
                    await api.healthCheck(HEALTH_TIMEOUT_MS);
                    set({ backendStatus: 'online' });
                    return true;
                } catch {
                    if (attempt === HEALTH_MAX_ATTEMPTS) break;
                    set({ backendStatus: 'waking' });
                    await sleep(HEALTH_RETRY_DELAY_MS);
                }
            }
            set({ backendStatus: 'offline' });
            return false;
        } finally {
            clearTimeout(notice);
        }
    },
}));

export default useStore;
