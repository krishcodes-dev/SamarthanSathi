# 0023. In-process per-IP rate limits on the write routes

- **Status:** Accepted
- **Date:** 2026-12-09
- **Gameplan ref:** Phase 5.3 (Phase 7.4 extends it)

## Context

The public demo has no auth until Phase 7, so anyone with the link can write. Each write is cheap
for a script and not for us: preview and submit run spaCy and may call Nominatim, and every submit
adds a row. The API runs as one uvicorn worker in one container (ADR 0022).

## Decision

- `app/core/rate_limit.py`: a `RateLimit` FastAPI dependency counting calls per client IP in a
  fixed 60-second window, in memory. Over the limit it answers `429 {"detail": "Too many requests:
  …"}` with a `Retry-After` header (seconds until the window ends), in the ADR 0014 error shape.
- Limits per IP per minute, each a named constant with its reason in the module: preview 30,
  submit 10, dispatch 30, feedback 10 (the two feedback routes share one budget). Reads are not
  limited.
- **Client address behind Render's proxy.** The socket peer on Render is Render's proxy, so every
  user would share one bucket. Render's proxy *appends* the address it received the connection from
  to `X-Forwarded-For` and does not clear what the client sent, so the leftmost entry can be forged
  by anyone. `TRUSTED_PROXY_HOPS` (default 0) says how many proxies append; the client is the Nth
  entry **from the right**. Render sets it to 1 (`render.yaml`). With 0 (local runs, tests) the
  header is ignored. Uvicorn's own `--proxy-headers` is left at its default, which trusts only
  127.0.0.1, so it never rewrites the address on Render.
- Tests reset every limiter before each test (`tests/conftest.py → fresh_rate_limits`).

## Consequences

- Counts are lost on restart and are per process: right for one worker; several workers or
  instances would each allow the full limit. Then the counters move to Postgres or Redis.
- A fixed window lets a client make up to twice the limit across a window boundary. Acceptable for a
  demo; a sliding window if it matters.
- Memory holds only the IPs seen in the current window (the dict is cleared when a window ends).
- **Unverified:** Render doesn't document its header behaviour. If Render (or Cloudflare in front
  of it) ever adds a second hop, the rightmost entry becomes a proxy address and every user shares
  one bucket: limits get stricter, never forgeable. `docs/deploy.md` has a check to run after the
  first deploy.
- Users behind one NAT (a campus, an office) share a budget. The limits are set high enough for a
  few people at once.

## Alternatives considered

- **slowapi:** a dependency for what fits in one small module, and its default key function reads
  the socket peer, which is the problem to solve here.
- **Leftmost `X-Forwarded-For` entry:** what a lot of examples use; forgeable on Render.
- **Render/Cloudflare rate limiting:** not available on the free plan.
