import { create } from 'zustand';
import api, {
    ApiError,
    setAccessToken,
    setUnauthorizedHandler,
    type Session,
    type User,
} from '../api/client';
import {
    HEALTH_MAX_ATTEMPTS,
    HEALTH_RETRY_DELAY_MS,
    HEALTH_TIMEOUT_MS,
    WAKE_NOTICE_MS,
} from './useStore';

// restoring: the first /auth/refresh is out. waking: it is slow or failing, so the free server is
// probably asleep. unreachable: every try failed. Then signedIn or signedOut.
export type SessionStatus = 'restoring' | 'waking' | 'unreachable' | 'signedIn' | 'signedOut';

type State = {
    status: SessionStatus;
    user: User | null;
    /** On load: swap the refresh cookie for a session, waiting out a sleeping server. */
    restore: () => Promise<void>;
    /** After a 401: one refresh; true if there is a new access token. */
    refresh: () => Promise<boolean>;
    signIn: (email: string, password: string) => Promise<void>;
    signOut: () => Promise<void>;
};

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

// The server answered "no session" (401), or refused the request (403): retrying won't help.
const isAnswer = (err: unknown) =>
    err instanceof ApiError && (err.status === 401 || err.status === 403);

// One refresh at a time: two calls that 401 together share it, so a tab never sends two. Another
// tab sending the same cookie is covered by the server's 30 s reuse grace (ADR 0027).
let inFlight: Promise<Session> | null = null;
function refreshOnce(timeout?: number): Promise<Session> {
    inFlight ??= api
        .refresh(timeout)
        .then((session) => {
            // A 200 without a token (a proxy's page, say) is no session either.
            if (!session?.access_token || !session.user) throw new ApiError('No session', 401);
            return session;
        })
        .finally(() => {
            inFlight = null;
        });
    return inFlight;
}

const useSession = create<State>((set, get) => {
    const start = (session: Session) => {
        setAccessToken(session.access_token);
        set({ status: 'signedIn', user: session.user });
    };
    const end = () => {
        setAccessToken(null);
        set({ status: 'signedOut', user: null });
    };

    return {
        status: 'restoring',
        user: null,

        restore: async () => {
            set({ status: 'restoring' });
            const notice = setTimeout(() => {
                if (get().status === 'restoring') set({ status: 'waking' });
            }, WAKE_NOTICE_MS);
            try {
                for (let attempt = 1; attempt <= HEALTH_MAX_ATTEMPTS; attempt++) {
                    try {
                        start(await refreshOnce(HEALTH_TIMEOUT_MS));
                        return;
                    } catch (err) {
                        if (isAnswer(err)) return end();
                        if (attempt === HEALTH_MAX_ATTEMPTS) break;
                        set({ status: 'waking' });
                        await sleep(HEALTH_RETRY_DELAY_MS);
                    }
                }
                set({ status: 'unreachable' });
            } finally {
                clearTimeout(notice);
            }
        },

        refresh: async () => {
            try {
                start(await refreshOnce());
                return true;
            } catch (err) {
                // Signed out only when the server says so; a network blip keeps the session.
                if (isAnswer(err)) end();
                return false;
            }
        },

        signIn: async (email, password) => {
            start(await api.login(email, password));
        },

        signOut: async () => {
            try {
                await api.logout();
            } catch {
                // Signed out here either way; the cookie dies at the nightly reset at the latest.
            }
            end();
        },
    };
});

setUnauthorizedHandler(() => useSession.getState().refresh());

export default useSession;
