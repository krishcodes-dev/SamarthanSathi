import { vi } from 'vitest';

/**
 * Pretend the window is `width` px wide: window.matchMedia answers `(min-width: Npx)` queries
 * against it (jsdom has no matchMedia). Other queries (reduced motion) answer false, or true when
 * listed in `matching`. Undone by vi.unstubAllGlobals after each test.
 */
export function setWidth(width: number, matching: string[] = []) {
    vi.stubGlobal('matchMedia', (query: string) => {
        const min = /\(min-width:\s*(\d+)px\)/.exec(query);
        return {
            matches: min ? width >= Number(min[1]) : matching.includes(query),
            media: query,
            addEventListener: () => {},
            removeEventListener: () => {},
        };
    });
}
