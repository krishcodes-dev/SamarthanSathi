# 0016. TypeScript with API types generated from the OpenAPI schema

- **Status:** Accepted
- **Date:** 2026-12-09
- **Gameplan ref:** O1, Phase 3.8

## Context

The frontend was plain JavaScript, and its idea of the API was written by hand. That's how the
contract bugs found in the investigation survived: a duplicate `submitDispatcherFeedback` key in
`src/api/client.js` (the second definition, calling a route that doesn't exist, silently replaced
the first), urgency colours that compared `'U1'` with the `'U1 - Critical'` the backend sends, and
correction options (`fire`, `police`) that aren't resource types. FastAPI already describes every
route and model in its OpenAPI schema, so the types can come from the backend instead of being
written a second time.

## Decision

- The frontend is TypeScript with `strict: true`. `npm run typecheck` runs `tsc --noEmit`; Vite
  still does the build (it strips types and doesn't check them).
- `backend/scripts/export_openapi.py` imports the app and prints `app.openapi()`. It needs no
  database and no running server: the engine is created on first use (ADR 0012), and the script
  sets a placeholder `DATABASE_URL` only so settings load.
- `npm run gen:api` (also `make gen-api`) pipes that schema through `openapi-typescript
  --enum-values` into `frontend/src/api/schema.ts`. The file is committed, so the frontend builds
  without Python. `--enum-values` also exports the enum values as runtime arrays (for example
  `resourceTypeValues`), so a dropdown can list the real values instead of a copy.
- CI's `api-types` job regenerates the file and fails on `git diff --exit-code`, so a backend
  contract change can't land without the matching frontend types.
- The generated file is excluded from Prettier and eslint; it's never edited by hand.
- `any` is allowed only at a commented boundary (for example, where a response field is typed
  `dict` on the backend).

## Consequences

- A field renamed or removed on the backend becomes a type error in the frontend, in the same PR.
- Responses typed loosely on the backend (`dict`, `list[dict[str, Any]]`) are just as loose in the
  generated types. The queue item's `extraction` and `urgency_analysis` are `dict` until Phase 6
  (they keep reading the JSON payloads), so the frontend narrows them in one commented place.
- `openapi-typescript` 7 needs TypeScript 5 (its peer range is `^5.x`); TypeScript 7 (the native
  compiler) has no JavaScript API yet. TypeScript is pinned to `^5` until that changes.
- Regenerating needs the backend's Python environment, because the schema comes from importing the
  app. CI installs `requirements.txt` for that job.

## Alternatives considered

- **Hand-written TypeScript interfaces:** the same drift as before, just typed.
- **Fetch the schema from a running server (`/openapi.json`):** needs the backend and a database
  up for every regeneration, and in CI.
- **A generated client (openapi-fetch, orval):** replaces the axios client and its error handling.
  That's more change than the contract fixes need; types alone are enough for now.
- **Generate at build time instead of committing the file:** the frontend build would then need
  Python and spaCy.
