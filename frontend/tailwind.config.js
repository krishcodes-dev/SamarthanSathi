/** @type {import('tailwindcss').Config} */
// The design tokens (docs/design/README.md). Each colour is a CSS variable in src/index.css,
// "R G B", so opacity modifiers work: bg-u1/10 is the U1 hue at 10 %. The shared classes (buttons,
// cards, chips, fields) are in src/index.css; the urgency styles in src/utils/urgency.ts.
const token = (name) => `rgb(var(--c-${name}) / <alpha-value>)`;
const TOKENS = [
    'canvas',
    'surface',
    'elevated',
    'fg',
    'muted',
    'line',
    'control',
    'brand',
    'ring',
    'link',
    'u1',
    'u2',
    'u3',
    'u4',
    'u5',
    'success',
    'warning',
    'danger',
    'info',
];

export default {
    content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
    theme: {
        // Replaces Tailwind's palette: only the tokens exist, so bg-white or text-gray-600 build
        // to nothing (and src/test/palette.test.ts fails on them).
        colors: {
            transparent: 'transparent',
            current: 'currentColor',
            inherit: 'inherit',
            ...Object.fromEntries(TOKENS.map((name) => [name, token(name)])),
        },
        // The type scale, 12/14/16/20/24/32/48/72 px, and nothing between.
        fontSize: {
            xs: ['0.75rem', { lineHeight: '1rem' }],
            sm: ['0.875rem', { lineHeight: '1.25rem' }],
            base: ['1rem', { lineHeight: '1.5rem' }],
            lg: ['1.25rem', { lineHeight: '1.75rem' }],
            '2xl': ['1.5rem', { lineHeight: '2rem' }],
            '3xl': ['2rem', { lineHeight: '2.5rem' }],
            '5xl': ['3rem', { lineHeight: '1.1' }],
            '7xl': ['4.5rem', { lineHeight: '1.05' }],
        },
        extend: {
            // A bare `border` (or `divide-y`) draws the divider token, not currentColor.
            borderColor: { DEFAULT: token('line') },
            fontFamily: {
                sans: ['"Manrope Variable"', 'Manrope', 'system-ui', 'sans-serif'],
            },
        },
    },
    plugins: [],
};
