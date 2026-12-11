import { expect, test } from 'vitest';
import { createSseParser, toLiveEvent } from './sse';

const EVENT = '{"kind": "request_changed", "id": "abc"}';

test('one event: its data, once the blank line ends it', () => {
    const parser = createSseParser();
    expect(parser.push(`data: ${EVENT}\n`)).toEqual([]);
    expect(parser.push('\n')).toEqual([EVENT]);
});

test('an event split across chunks anywhere, even mid-line', () => {
    const parser = createSseParser();
    const text = `data: ${EVENT}\n\n`;
    const out = [...text].flatMap((char) => parser.push(char));
    expect(out).toEqual([EVENT]);
});

test('several events in one chunk', () => {
    const parser = createSseParser();
    expect(parser.push('data: a\n\ndata: b\n\n')).toEqual(['a', 'b']);
});

test('comments (the heartbeat) are ignored, and a blank line after one sends nothing', () => {
    const parser = createSseParser();
    expect(parser.push(': connected\n\n: heartbeat\n\n')).toEqual([]);
    expect(parser.push(': heartbeat\ndata: a\n\n')).toEqual(['a']);
});

test('several data lines join with a newline; other fields are ignored', () => {
    const parser = createSseParser();
    expect(parser.push('event: x\nid: 7\nretry: 10\ndata: one\ndata:two\n\n')).toEqual([
        'one\ntwo',
    ]);
});

test('\\r\\n and \\r line endings, a \\r\\n split between chunks included', () => {
    const parser = createSseParser();
    expect(parser.push('data: a\r\n\r\ndata: b\r\r')).toEqual(['a', 'b']);
    expect(parser.push('data: c\r')).toEqual([]);
    expect(parser.push('\n\r')).toEqual(['c']); // the \n finishes "data: c"; \r is the blank line
    expect(parser.push('\ndata: d\n\n')).toEqual(['d']); // no stray blank line from that \n
});

test('toLiveEvent takes a kind and an id and refuses anything else', () => {
    expect(toLiveEvent(EVENT)).toEqual({ kind: 'request_changed', id: 'abc' });
    for (const bad of [
        '',
        'nope',
        '[]',
        'null',
        '{"kind": "deleted", "id": "x"}',
        '{"kind": "request_changed"}',
    ])
        expect(toLiveEvent(bad)).toBeNull();
});
