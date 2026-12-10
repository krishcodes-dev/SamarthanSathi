import { expect, test } from 'vitest';
import { timeAgo } from './time';

const NOW = Date.parse('2026-12-09T12:00:00Z');

test.each([
    ['2026-12-09T11:59:30Z', 'just now'],
    ['2026-12-09T11:55:00Z', '5 min ago'],
    ['2026-12-09T09:00:00Z', '3 h ago'],
    ['2026-12-08T11:00:00Z', '1 day ago'],
    ['2026-12-06T12:00:00Z', '3 days ago'],
    ['2026-12-09T12:05:00Z', 'just now'], // a clock slightly ahead never shows a negative time
])('%s is shown as "%s"', (iso, expected) => {
    expect(timeAgo(iso, NOW)).toBe(expected);
});
