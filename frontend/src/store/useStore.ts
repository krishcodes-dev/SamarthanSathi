import { create } from 'zustand';
import api, { type QueueItem, type RequestMatches } from '../api/client';
import { playAlertSound } from '../utils/SoundManager';

type NotificationType = 'success' | 'error' | 'info';
type Notification = { id: number; type: NotificationType; message: string };
type ByRequest<T> = Record<string, T>;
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

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

type State = {
    requests: QueueItem[];
    resourceMatches: ByRequest<RequestMatches>;
    loading: { queue: boolean; matches: ByRequest<boolean> };
    error: { queue: string | null; matches: ByRequest<string | null> };
    notifications: Notification[];
    backendStatus: BackendStatus;
    fetchQueue: (limit?: number) => Promise<void>;
    fetchMatches: (requestId: string) => Promise<void>;
    addNotification: (type: NotificationType, message: string) => void;
    removeNotification: (id: number) => void;
    connectBackend: () => Promise<boolean>;
};

const errorMessage = (err: unknown): string => (err as Error).message;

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

    notifications: [], // { id, type: 'success'|'error'|'info', message }
    backendStatus: 'checking',

    // ===== ACTIONS =====

    fetchQueue: async (limit = 50) => {
        set((state) => ({
            loading: { ...state.loading, queue: true },
            error: { ...state.error, queue: null },
        }));

        try {
            const previousRequests = get().requests;
            const data = await api.getQueue(limit);

            // Alerting Logic: Check for new requests
            if (previousRequests.length > 0 && data.length > 0) {
                const prevIds = new Set(previousRequests.map((r) => r.id));
                const newRequests = data.filter((r) => !prevIds.has(r.id));

                if (newRequests.length > 0) {
                    // 1. Play Sound
                    playAlertSound('default');

                    // 2. Flash Title
                    document.title = `(${newRequests.length}) New Crisis! | SamarthanSathi`;
                    setTimeout(() => {
                        document.title = 'SamarthanSathi - Dispatch';
                    }, 4000);

                    // 3. Toast
                    newRequests.forEach((req) => {
                        // Truncate text for the toast
                        const text =
                            req.raw_text.length > 40
                                ? req.raw_text.slice(0, 40) + '...'
                                : req.raw_text;

                        get().addNotification('info', `New Report: ${text}`);
                    });
                }
            }

            set({ requests: data });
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

    addNotification: (type, message) => {
        const id = Date.now();
        set((state) => ({
            notifications: [...state.notifications, { id, type, message }],
        }));

        setTimeout(() => {
            set((state) => ({
                notifications: state.notifications.filter((n) => n.id !== id),
            }));
        }, 5000);
    },

    removeNotification: (id) => {
        set((state) => ({
            notifications: state.notifications.filter((n) => n.id !== id),
        }));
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
