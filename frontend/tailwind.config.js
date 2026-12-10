/** @type {import('tailwindcss').Config} */
// The shared classes (buttons, cards, chips, fields) are in src/index.css; urgency colours in
// src/utils/urgency.ts.
export default {
    content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
    theme: { extend: {} },
    plugins: [],
};
