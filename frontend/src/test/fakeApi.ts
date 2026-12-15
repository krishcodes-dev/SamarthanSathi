import type { AxiosAdapter, InternalAxiosRequestConfig } from 'axios';
import { apiClient } from '../api/client';

export type Sent = {
    method: string;
    url: string;
    params?: unknown;
    body: unknown;
    /** The Authorization header, if any */
    auth?: string;
    /** Whether cookies go along (only the auth routes send them) */
    withCredentials?: boolean;
};
export type Reply = { status: number; data: unknown };

/** Route every request through `reply` instead of the network; returns what was sent. */
/** `reply` may return a promise, to hold a request open (a server waking up). */
export function fakeApi(
    reply: (sent: Sent) => Reply | Promise<Reply> = () => ({ status: 200, data: {} }),
): Sent[] {
    const sent: Sent[] = [];
    const adapter: AxiosAdapter = async (config: InternalAxiosRequestConfig) => {
        const request: Sent = {
            method: (config.method ?? 'get').toUpperCase(),
            // Like axios: an absolute url ignores baseURL.
            url: /^https?:/.test(config.url ?? '')
                ? config.url!
                : `${config.baseURL ?? ''}${config.url ?? ''}`,
            params: config.params,
            body: config.data ? JSON.parse(config.data) : undefined,
            auth: config.headers?.Authorization as string | undefined,
            withCredentials: config.withCredentials,
        };
        sent.push(request);
        const { status, data } = await reply(request);
        const response = { data, status, statusText: '', headers: {}, config };
        if (status >= 400) {
            const { AxiosError } = await import('axios');
            throw new AxiosError('fake', String(status), config, {}, response);
        }
        return response;
    };
    apiClient.defaults.adapter = adapter;
    return sent;
}
