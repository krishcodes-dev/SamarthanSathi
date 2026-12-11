import { vi } from 'vitest';

/** One request for the live stream, as the fake server saw it. */
export type Connection = {
    url: string;
    /** The Authorization header, if any */
    auth?: string;
    /** The answer's status (200 for an open stream) */
    status: number;
    /** Send text down an open stream, e.g. 'data: {...}\n\n' */
    send: (text: string) => void;
    /** End the stream from the server's side, as at token expiry */
    end: () => void;
    /** True once the client has aborted it */
    aborted: () => boolean;
};

/**
 * Replace fetch with a fake live stream. `status(n)` answers connection number n (from 0); 200
 * opens a stream the test drives through the returned connections. Returns them as they come.
 */
export function fakeStream(status: (n: number) => number = () => 200): Connection[] {
    const connections: Connection[] = [];
    const encoder = new TextEncoder();
    vi.stubGlobal(
        'fetch',
        vi.fn(async (url: string, init: RequestInit = {}) => {
            const code = status(connections.length);
            let controller!: ReadableStreamDefaultController<Uint8Array>;
            const body = new ReadableStream<Uint8Array>({
                start: (c) => {
                    controller = c;
                },
            });
            const signal = init.signal;
            let ended = false;
            signal?.addEventListener('abort', () => {
                if (!ended) controller.error(new DOMException('Aborted', 'AbortError'));
                ended = true;
            });
            const headers = (init.headers ?? {}) as Record<string, string>;
            connections.push({
                url,
                auth: headers.Authorization,
                status: code,
                send: (text) => controller.enqueue(encoder.encode(text)),
                end: () => {
                    ended = true;
                    controller.close();
                },
                aborted: () => signal?.aborted ?? false,
            });
            if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
            return { ok: code < 400, status: code, body } as unknown as Response;
        }),
    );
    return connections;
}
