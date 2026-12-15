// No raw palette classes in src/ (docs/design/README.md): every colour is a token, so the dark
// theme and its contrast checks (contrast.test.ts) cover the whole app. tailwind.config.js has no
// palette either, so bg-white would build to nothing; this says where it was written.
import { expect, test } from 'vitest';

const SOURCES: Record<string, string> = import.meta.glob(
    ['../**/*.{ts,tsx,css}', '!../**/*.test.{ts,tsx}', '!../api/schema.ts'],
    { query: '?raw', import: 'default', eager: true },
);

const HUES =
    'slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose';
const UTILITIES =
    'bg|text|border(?:-[trblxyse])?|divide|ring|ring-offset|outline|from|via|to|fill|stroke|decoration|placeholder|accent|caret|shadow';
const RAW = new RegExp(
    `(?<![\\w-])(?:${UTILITIES})-(?:(?:${HUES})-\\d{2,3}|white|black)(?![\\w-])`,
    'g',
);

test('the scan reads the source files', () => {
    expect(Object.keys(SOURCES).length).toBeGreaterThan(40);
});

test('no raw palette class in src/', () => {
    const found = Object.entries(SOURCES).flatMap(([path, text]) =>
        [...text.matchAll(RAW)].map((m) => `${path.replace('../', 'src/')}: ${m[0]}`),
    );
    expect(found).toEqual([]);
});

test('the pattern catches what it should, and not the tokens', () => {
    const hits = (s: string) => [...s.matchAll(RAW)].map((m) => m[0]);
    expect(hits('bg-white hover:bg-gray-100 text-red-700/50 border-l-blue-500')).toEqual([
        'bg-white',
        'bg-gray-100',
        'text-red-700',
        'border-l-blue-500',
    ]);
    expect(hits('bg-surface text-u1 border-u1/30 bg-brand text-canvas notice-danger')).toEqual([]);
});
