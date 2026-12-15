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
        extend: {
            colors: Object.fromEntries(TOKENS.map((name) => [name, token(name)])),
            fontFamily: {
                sans: ['"Manrope Variable"', 'Manrope', 'system-ui', 'sans-serif'],
            },
            // The type scale is 12/14/16/20/24/32/48/72: lg and 3xl move onto it.
            fontSize: {
                lg: ['1.25rem', { lineHeight: '1.75rem' }],
                '3xl': ['2rem', { lineHeight: '2.5rem' }],
            },
        },
    },
    plugins: [],
};
