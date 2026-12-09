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
  entry **from the right**. Render sets it to 3 (`render.yaml`), measured as below. With 0 (local
  runs, tests) the header is ignored. Uvicorn's own `--proxy-headers` is left at its default, which trusts only
  127.0.0.1, so it never rewrites the address on Render.
- Tests reset every limiter before each test (`tests/conftest.py → fresh_rate_limits`).

## Consequences

- Counts are lost on restart and are per process: right for one worker; several workers or
  instances would each allow the full limit. Then the counters move to Postgres or Redis.
- A fixed window lets a client make up to twice the limit across a window boundary. Acceptable for a
  demo; a sliding window if it matters.
- Memory holds only the IPs seen in the current window (the dict is cleared when a window ends).
- If Render ever changes its proxy chain, the count is wrong again. One hop too few keys on a proxy
  address (shared buckets, stricter, never forgeable); one too many keys on a client-sent entry
  (forgeable). `docs/deploy.md` §10 is the check to rerun.
- Users behind one NAT (a campus, an office) share a budget. The limits are set high enough for a
  few people at once.

## Evidence: the hop count on Render (2026-12-09)

The first value, 1, came from community posts; Render doesn't document its proxy chain. The live
§10 check failed with it: 31 forged-header previews in a row all got 200, and within one window
fresh connections got a mix of 200 and 429. The limiter was keying on a proxy address that changed
from connection to connection, so visitors shared a handful of buckets.

To measure the chain, a temporary route (`GET /debug/forwarded`, PR #10, removed in the next PR)
echoed only the caller's `X-Forwarded-For` list, `True-Client-IP`, `CF-Connecting-IP`,
`X-Real-IP` and socket peer. It was probed from one machine. The real public IPv4 address came
from three independent services (ipify, icanhazip, checkip.amazonaws.com), which agreed. The probe
used fresh and kept-alive connections, through both the custom domain and `onrender.com`, with no
forged header, a forged `X-Forwarded-For` (one entry and a chain of two), a forged `True-Client-IP`,
a forged `CF-Connecting-IP`, and all of them at once:

- `X-Forwarded-For` was always `[client-sent entries…, real IP, Cloudflare edge (varies),
  Render load balancer (= socket peer, one of three 10.x addresses)]`. The 3rd entry from the right
  was the real IP in every one of the 40 answered requests; forged entries only ever appeared to
  its left.
- `True-Client-IP` and `CF-Connecting-IP` both held the real IP; a forged `True-Client-IP` didn't
  change it.
- Any request carrying a `CF-Connecting-IP` header was refused by Cloudflare (403, error 1000)
  before reaching Render.
- `X-Real-IP` was absent.

Chosen: a fixed `TRUSTED_PROXY_HOPS=3`. It matched every time and no forged header moved it, and it
keeps the header-free code path. `True-Client-IP` also held up, but it would tie the app to a
Cloudflare header that Render doesn't document.

## Alternatives considered

- **slowapi:** a dependency for what fits in one small module, and its default key function reads
  the socket peer, which is the problem to solve here.
- **Leftmost `X-Forwarded-For` entry:** what a lot of examples use; forgeable on Render.
- **`True-Client-IP`:** correct and unforgeable in the probe, but an undocumented Cloudflare header
  on Render; a hop count is plain `X-Forwarded-For` handling.
- **Render/Cloudflare rate limiting:** not available on the free plan.
