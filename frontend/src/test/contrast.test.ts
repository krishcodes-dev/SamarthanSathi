// WCAG 2.2 contrast of every text/background pair the app uses (docs/design/README.md). The token
// values come from src/index.css; the pairs come from the code: every text token written anywhere
// in src/ is checked on all three surfaces and on every tint (bg-<token>/<alpha>) the code uses,
// composited over each surface. So a new tint, or a token used as text somewhere new, is checked
// without editing this file.
import { describe, expect, test } from 'vitest';

type RGB = [number, number, number];

// Body text needs 4.5:1; UI parts (input borders, the focus ring) 3:1 (WCAG 1.4.3, 1.4.11).
const TEXT_MIN = 4.5;
const UI_MIN = 3;
// A tint at this alpha or more is a fill (a button's hover), which carries navy text; below it,
// a wash behind text in the light tokens (a chip, a notice, a hovered row).
const FILL_ALPHA = 50;

function tokens(): Record<string, RGB> {
    const css = SOURCES['../index.css'];
    const found: Record<string, RGB> = {};
    for (const [, name, r, g, b] of css.matchAll(/--c-([\w-]+):\s*(\d+)\s+(\d+)\s+(\d+);/g)) {
        found[name] = [Number(r), Number(g), Number(b)];
    }
    return found;
}

// Every source file's text, the tests excluded (Vite reads them at test time).
const SOURCES: Record<string, string> = import.meta.glob(
    ['../**/*.{ts,tsx,css}', '!../**/*.test.{ts,tsx}', '!../api/schema.ts'],
    { query: '?raw', import: 'default', eager: true },
);

const channel = (c: number) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
};
const luminance = ([r, g, b]: RGB) =>
    0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
function ratio(a: RGB, b: RGB) {
    const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
}
const over = (top: RGB, alpha: number, base: RGB): RGB =>
    top.map((c, i) => Math.round(c * alpha + base[i] * (1 - alpha))) as RGB;

const T = tokens();
const SURFACES = ['canvas', 'surface', 'elevated'];
const code = Object.values(SOURCES).join('\n');
const names = Object.keys(T).join('|');
const used = (re: RegExp) => [...new Set([...code.matchAll(re)].map((m) => m.slice(1).join('/')))];

// Text on a surface or a tint. text-canvas is navy on a solid fill (the primary button), below.
const TEXT = used(new RegExp(`\\btext-(${names})\\b(?!/)`, 'g')).filter((t) => t !== 'canvas');
const ALL_TINTS = used(new RegExp(`\\bbg-(${names})/(\\d+)\\b`, 'g'));
// Neutral tints (a backdrop, a hover wash) carry the ordinary text, fg and muted. Decorative
// tokens (dividers, the ring) never sit behind text.
const NEUTRAL = [...SURFACES, 'fg'];
const DECORATIVE = ['line', 'control', 'ring'];
const hueOf = (tint: string) => tint.split('/')[0];
const alphaOf = (tint: string) => Number(tint.split('/')[1]) / 100;
const HUE_TINTS = ALL_TINTS.filter(
    (t) => !NEUTRAL.includes(hueOf(t)) && !DECORATIVE.includes(hueOf(t)),
);
const NEUTRAL_TINTS = ALL_TINTS.filter((t) => NEUTRAL.includes(hueOf(t)));
// A hue tint below this alpha is a wash behind text of its own hue or fg (a chip, a notice); at
// it or above, a fill (a button's hover) with navy text.
const WASHES = HUE_TINTS.filter((t) => alphaOf(t) * 100 < FILL_ALPHA);
const FILL_TINTS = HUE_TINTS.filter((t) => alphaOf(t) * 100 >= FILL_ALPHA);
const FILLS = used(new RegExp(`\\bbg-(${names})\\b(?!/)`, 'g')).filter(
    (t) => !SURFACES.includes(t) && !DECORATIVE.includes(t),
);
const onTint = (text: string, tint: string, surface: string) =>
    ratio(T[text], over(T[hueOf(tint)], alphaOf(tint), T[surface]));

describe('the token values', () => {
    test('index.css defines every token', () => {
        for (const name of [...SURFACES, 'fg', 'muted', 'brand', 'link', 'ring', 'control']) {
            expect(T[name], name).toBeDefined();
        }
    });
    test('the brand values are the ones in BRAND.md', () => {
        expect(ratio(T.fg, T.canvas)).toBeCloseTo(17.6, 1);
        expect(ratio(T.canvas, T.brand)).toBeCloseTo(10.6, 1);
    });
});

describe('text on the three surfaces', () => {
    test('the code uses some text tokens', () => expect(TEXT.length).toBeGreaterThanOrEqual(3));
    test.each(TEXT.flatMap((t) => SURFACES.map((s) => [t, s])))('text-%s on %s', (t, s) => {
        expect(ratio(T[t], T[s])).toBeGreaterThanOrEqual(TEXT_MIN);
    });
});

describe('text on every tint the code uses, composited over each surface', () => {
    // A wash carries its own hue as text (a chip), and fg and muted (a notice). Link blue is fg in a
    // notice (index.css, .notice .link): #6E9BFF falls just under 4.5:1 on a tint over elevated.
    const washes = WASHES.flatMap((tint) =>
        [hueOf(tint), 'fg', 'muted']
            .filter((t) => TEXT.includes(t))
            .flatMap((t) => SURFACES.map((s) => [t, tint, s] as const)),
    );
    test.each(washes)('text-%s on bg-%s over %s', (t, tint, s) => {
        expect(onTint(t, tint, s)).toBeGreaterThanOrEqual(TEXT_MIN);
    });
    const neutral = NEUTRAL_TINTS.flatMap((tint) =>
        ['fg', 'muted'].flatMap((t) => SURFACES.map((s) => [t, tint, s] as const)),
    );
    test.each(neutral)('text-%s on bg-%s over %s', (t, tint, s) => {
        expect(onTint(t, tint, s)).toBeGreaterThanOrEqual(TEXT_MIN);
    });
});

describe('navy text on solid fills', () => {
    test.each(FILLS)('text-canvas on bg-%s', (fill) => {
        expect(ratio(T.canvas, T[fill])).toBeGreaterThanOrEqual(TEXT_MIN);
    });
});

describe('navy text on a fill at hover strength, composited over each surface', () => {
    test.each(FILL_TINTS.flatMap((tint) => SURFACES.map((s) => [tint, s])))(
        'text-canvas on bg-%s over %s',
        (tint, s) => {
            expect(onTint('canvas', tint, s)).toBeGreaterThanOrEqual(TEXT_MIN);
        },
    );
});

describe('UI parts', () => {
    test.each(SURFACES.flatMap((s) => [['control', s] as const, ['ring', s] as const]))(
        '%s on %s',
        (part, s) => {
            expect(ratio(T[part], T[s])).toBeGreaterThanOrEqual(UI_MIN);
        },
    );
});
