import { useEffect, useRef } from 'react';
import api, { ApiError } from '../api/client';
import { createSseParser, toLiveEvent, type LiveEvent } from '../api/sse';
import useSession from '../store/useSession';

// After a drop, wait LIVE_RETRY_BASE_MS, then twice as long each time, up to LIVE_RETRY_MAX_MS:
// quick after a blip, gentle on a server that is down or waking.
export const LIVE_RETRY_BASE_MS = 1_000;
export const LIVE_RETRY_MAX_MS = 30_000;
// Each wait is between half and all of that, at random, so tabs dropped by the same restart don't
// all reconnect in the same instant.
export const LIVE_RETRY_JITTER = 0.5;
// Live updates refetch a page's list at most this often: a burst of events (a dispatch announces the
// request and the resource; several dispatchers at work) costs one or two requests, not dozens.
export const LIVE_REFETCH_MS = 2_000;

/** How long to wait before reconnect number `attempt` (0 for the first after a good stream). */
export function retryDelay(attempt: number, random: () => number = Math.random): number {
    const capped = Math.min(LIVE_RETRY_MAX_MS, LIVE_RETRY_BASE_MS * 2 ** attempt);
    return capped * (1 - LIVE_RETRY_JITTER * random());
}

/**
 * Calls `onEvent` for each live update while the page is open (ADR 0028), and `onOpen` each time a
 * stream opens, the first included: events sent while no stream was open (between the page's
 * first fetch and its first stream, or during a reconnect) are lost, so the page refetches then.
 * The stream is open only
 * while the tab is visible: a hidden tab closes it, so a forgotten tab doesn't keep the free server
 * awake; the page's own refetch on return (useRefetchOnReturn) catches up when it's visible again.
 * When the stream ends (the access token expired, or the connection dropped) it reconnects after
 * `retryDelay`; a 401 refreshes the session first (the shared refresh), and stops if that fails.
 */
export default function useLiveEvents(onEvent: (event: LiveEvent) => void, onOpen?: () => void) {
    const handler = useRef(onEvent);
    const opened = useRef(onOpen);
    useEffect(() => {
        handler.current = onEvent;
        opened.current = onOpen;
    });
    const signedIn = useSession((s) => s.status === 'signedIn');

    useEffect(() => {
        if (!signedIn) return;
        let stopped = false;
        let controller: AbortController | null = null;
        let timer: ReturnType<typeof setTimeout> | undefined;
        let attempt = 0;

        const close = () => {
            clearTimeout(timer);
            controller?.abort();
            controller = null;
        };
        const reconnect = () => {
            if (!stopped) timer = setTimeout(connect, retryDelay(attempt++));
        };

        async function connect() {
            if (stopped || document.visibilityState !== 'visible') return;
            const mine = new AbortController();
            controller = mine;
            try {
                const body = await api.openStream(mine.signal);
                attempt = 0; // a stream opened: the next drop starts the backoff again
                opened.current?.();
                const reader = body.getReader();
                const decoder = new TextDecoder();
                const parser = createSseParser();
                for (;;) {
                    const { value, done } = await reader.read();
                    if (done) break;
                    for (const data of parser.push(decoder.decode(value, { stream: true }))) {
                        const event = toLiveEvent(data);
                        if (event) handler.current(event);
                    }
                }
            } catch (err) {
                if (mine.signal.aborted) return; // closed on purpose: hidden tab or unmount
                const expired = err instanceof ApiError && err.status === 401;
                if (expired && !(await useSession.getState().refresh())) return; // signed out
            }
            if (!mine.signal.aborted) reconnect();
        }

        const onVisibility = () => {
            close();
            if (document.visibilityState === 'visible') {
                attempt = 0;
                connect();
            }
        };
        document.addEventListener('visibilitychange', onVisibility);
        connect();
        return () => {
            stopped = true;
            document.removeEventListener('visibilitychange', onVisibility);
            close();
        };
    }, [signedIn]);
}
