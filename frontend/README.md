# Frontend

The dispatcher dashboard: React 18, TypeScript (`strict`), Vite, Zustand, Tailwind.

```bash
npm ci
npm run dev         # http://localhost:5173 (backend on :8000, see VITE_API_BASE_URL)
npm test            # Vitest + React Testing Library
npm run typecheck   # tsc --noEmit
npm run lint        # eslint with typescript-eslint
npm run gen:api     # regenerate src/api/schema.ts from the backend's OpenAPI schema
```

API types are generated, never written by hand: see `docs/decisions/0016-typescript-with-generated-api-types.md`.
