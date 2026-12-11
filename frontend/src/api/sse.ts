/**
 * A Server-Sent Events parser for the live stream (ADR 0028), fed text as it arrives. Hand-written
 * because the stream is read with fetch, not EventSource: EventSource can't send the
 * Authorization header, and the token must not go in the URL (access logs record it).
 *
 * Only what the server sends is handled: `data:` lines (joined with "\n" when there are several),
 * comment lines starting with ":" (the heartbeat), and the blank line that ends an event. Other
 * fields (event, id, retry) are ignored. Lines may end in \n, \r\n or \r.
 */
export type SseParser = {
    /** Feed the next chunk of text; returns the data of every event it completed. */
    push: (chunk: string) => string[];
};

export function createSseParser(): SseParser {
    let buffer = ''; // text after the last complete line
    let data: string[] = []; // data lines of the event being read

    const line = (text: string, done: string[]) => {
        if (text === '') {
            if (data.length > 0) done.push(data.join('\n'));
            data = [];
            return;
        }
        if (text.startsWith(':')) return; // a comment: the heartbeat
        const colon = text.indexOf(':');
        const field = colon === -1 ? text : text.slice(0, colon);
        let value = colon === -1 ? '' : text.slice(colon + 1);
        if (value.startsWith(' ')) value = value.slice(1);
        if (field === 'data') data.push(value);
    };

    let afterCR = false; // the last chunk ended in \r: a \n starting this one belongs to it

    return {
        push(chunk) {
            const done: string[] = [];
            if (afterCR && chunk.startsWith('\n')) chunk = chunk.slice(1);
            afterCR = chunk.endsWith('\r');
            buffer += chunk;
            const lines = buffer.split(/\r\n|\r|\n/);
            buffer = lines.pop() ?? ''; // a chunk can end inside a line: keep it for next time
            for (const text of lines) line(text, done);
            return done;
        },
    };
}

/** What the stream's events carry: what changed, never its content. */
export type LiveEvent = {
    kind: 'request_created' | 'request_changed' | 'resource_changed';
    id: string;
};

/** An event's data as a LiveEvent; null for anything else, which is ignored. */
export function toLiveEvent(data: string): LiveEvent | null {
    try {
        const value: unknown = JSON.parse(data);
        if (typeof value !== 'object' || value === null) return null;
        const { kind, id } = value as Record<string, unknown>;
        const kinds = ['request_created', 'request_changed', 'resource_changed'];
        if (typeof kind !== 'string' || !kinds.includes(kind) || typeof id !== 'string')
            return null;
        return { kind: kind as LiveEvent['kind'], id };
    } catch {
        return null;
    }
}
