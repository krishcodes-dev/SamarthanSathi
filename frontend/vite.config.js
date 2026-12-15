import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Leaflet cancels a tile it no longer needs by setting its src to a data: GIF, which the CSP's
// img-src blocks (a console error on every pan). The build points it at the same GIF, served from
// public/ instead (ADR 0038). Fails if Leaflet stops holding the string, so an upgrade can't skip it.
const LEAFLET_EMPTY_GIF = "'data:image/gif;base64,R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs='"
const leafletEmptyImage = {
  name: 'leaflet-empty-image',
  transform(code, id) {
    if (!/node_modules\/leaflet\/dist\/leaflet-src\.js$/.test(id)) return null
    if (!code.includes(LEAFLET_EMPTY_GIF)) this.error('Leaflet no longer holds its empty-image data: URL')
    return { code: code.replace(LEAFLET_EMPTY_GIF, "'/leaflet-empty.gif'"), map: null }
  },
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), leafletEmptyImage],
  // Never inline an asset as a data: URL: the CSP (vercel.json) allows images and fonts only from
  // 'self'. scripts/check-no-data-urls.mjs checks the build.
  build: { assetsInlineLimit: 0 },
  test: {
    environment: 'jsdom',
    setupFiles: ['src/test/setup.ts'],
    // index.css as text, for the contrast test (src/test/contrast.test.ts) to read the tokens.
    css: { include: [/index\.css/] },
    coverage: { include: ['src/**/*.{ts,tsx}'], exclude: ['src/api/schema.ts', 'src/test/**'] },
  },
})
