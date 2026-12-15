// Fails if the built CSS or JS holds a data: URL. The CSP (vercel.json) allows images and fonts
// only from 'self', so an asset Vite inlined as data: (a small icon, a font subset) would be
// blocked in production while working in development. vite.config.js sets assetsInlineLimit to 0;
// this checks it held. Run after `vite build` (npm run build does).
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const dir = process.argv[2] ?? 'dist/assets';
// A URL, not a word: "data:" then a MIME type, as in url(data:font/woff2;base64,…). A plain
// `data:` object key in the JS doesn't match.
const DATA_URL = /data:(?:image|font|application|text|audio|video)\/[\w.+-]+[;,]/i;

const offenders = readdirSync(dir)
    .filter((name) => /\.(css|js)$/.test(name))
    .filter((name) => DATA_URL.test(readFileSync(join(dir, name), 'utf8')));

if (offenders.length) {
    console.error(`data: URLs in the build (blocked by the CSP): ${offenders.join(', ')}`);
    process.exit(1);
}
console.log(`No data: URLs in ${dir}`);
