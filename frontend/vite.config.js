import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // Never inline an asset as a data: URL: the CSP (vercel.json) allows images and fonts only from
  // 'self'. scripts/check-no-data-urls.mjs checks the build.
  build: { assetsInlineLimit: 0 },
  test: {
    environment: 'jsdom',
    setupFiles: ['src/test/setup.ts'],
    coverage: { include: ['src/**/*.{ts,tsx}'], exclude: ['src/api/schema.ts', 'src/test/**'] },
  },
})
