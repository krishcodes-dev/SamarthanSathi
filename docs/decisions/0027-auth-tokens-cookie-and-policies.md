# 0027. Auth: short JWTs, a rotated refresh cookie, one policy per route

- **Status:** Accepted
- **Date:** 2026-12-11
- **Gameplan ref:** Phase 7A (7.1, 7.2, the sign-in part of 7.5)

## Context

Until now every route was public, writes included (docs/architecture.md, "Known gaps"). Phase 7
adds two roles: a dispatcher works the queue, and an admin also edits providers and resources. The
API runs as one free Render instance with 512 MB, which also holds the spaCy model (ADR 0022). The
dashboard (`samarthansathi.krishcodes.dev`) and the API (`api.samarthansathi.krishcodes.dev`) are
different origins on the same site. The demo is public and its database is wiped every night.

## Decision

**Accounts.** A `users` table (email unique ignoring case, argon2id hash, role `admin` or
`dispatcher`, `disabled_at`). There is no sign-up route: the seed creates the two demo accounts,
with deterministic ids and published passwords, and the nightly reset restores them.

**Passwords.** argon2id through argon2-cffi at OWASP's minimum parameters: 19 MiB, 2 passes,
1 lane (`ARGON2_*` in `services/auth.py`). The library's default of 64 MiB would let a handful of
simultaneous logins use up the 512 MB. The API hashes and verifies on a dedicated pool of
`HASH_THREADS` = 2 threads (`check_password`, awaited with `run_in_executor`, shut down with the
app): at most 2 hashes at once (38 MiB), the rest queue, since the per-IP rate limit doesn't stop
many addresses logging in together. Never on the event loop, and never on the shared threadpool.
The first version capped the shared threadpool with a semaphore instead, and CI's docker job showed
memory growing from one wave of 6 simultaneous logins to the next (425, 443, 444 MiB; peak 447 of
the 450 gate): each threadpool thread that had ever hashed kept its freed 19 MiB, and that pool has
up to 40 threads. With its own 2 threads only those 2 ever hold argon2 memory, and CI checks that
the waves stay flat (at most 5 MiB of growth from wave 1 to wave 3, peak under 420 MiB). An unknown email still runs one verify against a
dummy hash, so the response time doesn't reveal which emails have accounts, and the answer is the
same 401 "Wrong email or password".

**Access token.** A JWT (PyJWT, HS256) with `sub`, `role`, `iat` and `exp`, valid 15 minutes,
signed with `JWT_SECRET`. It goes back in the login body and is kept only in the page's memory (not
`localStorage`, where any script on the page could read it). Routes trust it until it expires,
with no database read. In production the app refuses to start without a `JWT_SECRET` of at least
32 bytes, so Render keeps serving the previous version.

**Refresh token.** 32 random bytes in a cookie. The database stores only its SHA-256, along with
`family_id`, `expires_at` (7 days), `revoked_at` and `replaced_by`. A login starts a family. Each
refresh rotates the token: the old row is revoked and points at its replacement. Presenting a token
that was already rotated means two parties hold it, so the whole family is revoked and both must
sign in again (reuse detection). Logout revokes the family and clears the cookie. The refresh takes
a row lock, so two refreshes of the same token are handled one at a time.

**No cookie at all (December 2026).** Every page calls refresh on load, public ones too: it restores
a session and wakes the sleeping server. A signed-out visitor sends no cookie, and a 401 there made
the browser log an error on `/`, `/report`, `/status` and `/login`. So with no cookie the answer is
204 with no body: "not signed in" is an answer, not an error, and there is no cookie to clear. The
client already treated a reply without a token as signed out. Only that case changed: an unknown,
expired, revoked or reused token, or a disabled user, is still a 401 that clears the cookie; a wrong
`Origin` is still a 403 whether or not a cookie came; the rate limit is the same.

**Reuse grace.** Two tabs that load at the same moment send the same cookie. The first rotates it;
without a grace period the second would look like reuse and end both sessions. So a rotated token
presented again within `REFRESH_REUSE_GRACE` (30 s) of its rotation gets a new pair in the same
family, as long as the family is still live (a logout or a detected reuse in between ends the grace
too). After the window, reuse revokes the family as before. Within one tab, calls that get a 401 at
the same moment share one refresh (a single in-flight promise), so a tab never sends two.

The trade-off: a stolen refresh token replayed within 30 s of the real holder's refresh isn't
caught; the thief gets a working pair in the family. 30 s is far more than the gap between two
tabs loading together, even on a slow connection. An attacker who can read the HttpOnly cookie that quickly already
has the browser, and the family still dies the first time either party's token is replayed later.

**Cookie.** `HttpOnly; Secure; SameSite=Lax`, host-only (no `Domain`, so only the API's host
gets it), `Path=/api/v1/auth`, `Max-Age` 7 days. SameSite=Lax is enough because the dashboard and
the API are same-site: the browser still sends the cookie on the dashboard's own requests.
`REFRESH_COOKIE_SECURE=false` relaxes `Secure` for a local browser that drops Secure cookies on
`http://localhost` (Safari); Chrome, Firefox and Playwright don't need it, and production refuses
it.

**CSRF.** Only refresh and logout read the cookie, and both require the `Origin` header to be one
of `CORS_ORIGINS`. Every other route authenticates with the `Authorization` header, which a
cross-site form can't send.

**Rate limits.** Login: 10 a minute per IP, and 10 *failed* logins a minute per email. Refresh: 30
a minute per IP. The same fixed-window counters as ADR 0023. The per-email limit is checked before
the verify (`check`) and counted only on a failure (`count`), so signing in as someone can't lock
them out. The two published demo accounts (`DEMO_ACCOUNT_EMAILS`) skip it: their passwords are
public, so there is nothing to guess, and a script could otherwise keep every visitor out of the
shared demo a minute at a time. The per-IP limit still applies to them.

**Policies.** Three dependencies in `api/policies.py`. `public` reads a token if one is sent and
ignores a bad one. `require_dispatcher` accepts a dispatcher or an admin. `require_admin` accepts
an admin only. A missing or invalid token is 401 (with `WWW-Authenticate: Bearer`) and a wrong role
is 403, both in the usual `{"detail"}` shape. Every route declares exactly one policy.
`tests/test_auth_policies.py` walks the app's effective routes (FastAPI keeps included routers
nested, so it uses `iter_route_contexts`) and fails on a route with none, or with a set that
differs from the expected tables. It then checks that no token gets 401, a dispatcher on an admin
route gets 403, and each allowed role gets past the policy.

**Who did it.** Each audit event's `actor` is the caller's user id. That includes the automatic
status changes a dispatch causes. A public caller gets null. A request's `allowed_actions` depends
on the caller: empty for a signed-out reporter, the full list for either role.

## Consequences

- Unauthenticated writes are rejected, and the tests list who may call every route.
- A role change or a disabled account takes effect at the user's next refresh, at most
  15 minutes later, because access tokens aren't looked up. A disabled user's refresh revokes the
  family.
- A stolen refresh token replayed within `REFRESH_REUSE_GRACE` (30 s) of a rotation isn't
  detected as reuse (see "Reuse grace").
- The demo passwords are public by design. The nightly reset restores the accounts and empties
  `refresh_tokens`, so every session ends then.

## Alternatives considered

- **Session cookie for everything (no JWT):** every request would need a session lookup and CSRF
  protection on every write. A bearer token in memory needs neither.
- **Access token in `localStorage`:** it survives a reload, but any injected script can read it.
  The refresh cookie restores the session on reload instead.
- **Long-lived JWTs, no refresh:** they can't be revoked. Logout and disabling would mean nothing
  until expiry.
- **The library's argon2 defaults (64 MiB), or bcrypt:** the default memory is too high for
  512 MB. bcrypt isn't memory-hard, and OWASP prefers argon2id.
- **SameSite=Strict:** it would probably work too, since the refresh is a same-site request made
  by the dashboard page. It adds nothing here: the cookie's path is the auth routes only, and those
  are POSTs that check the Origin header, which Lax already keeps from cross-site senders.
  Lax is what the session prompt asked for.
