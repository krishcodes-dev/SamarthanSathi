# 0035. Limits on every request's input, and the security checks in CI

- **Status:** Accepted
- **Date:** 2026-12-12
- **Gameplan ref:** Phase 9, 9.5 (session 9A)

## Context

The security audit (Phase 9A) found three gaps in what the API accepts:

- No route limited its body. A 20 MB POST to `/requests/preview` was read whole and parsed before
  the 422, and the WhatsApp webhook has to read its body before it can check the signature. The
  API runs in 512 MB on Render Free, beside the spaCy model.
- Postgres refuses a NUL character in `text` and `jsonb`. One in a message, a corrected place or an
  email reached an insert or a query and became a 500; on a chat channel, a delivery that would
  fail on every retry.
- The submit, preview and feedback bodies ignored fields they don't define, where every other body
  refused them, and two feedback fields had no length limit.

CI also ran with the repository's default token permissions and movable action tags, and nothing
checked the dependencies or the history for known problems between audits.

## Decision

- **A body limit for every route** (`core/body_limit.py`): a pure ASGI middleware, innermost, so the
  413 carries CORS and the security headers. 128 KiB for every route (the largest real body, a
  5000-character message fully escaped with its corrections, is about 63 KB) and 3 MiB for the
  WhatsApp webhook (Meta's documented maximum payload). A Content-Length over the limit is refused
  before anything is read; a body without one is counted as it arrives.
- **One base for every request body** (`schemas/base.py → InputModel`): unknown fields are a 422,
  and so is any text field holding a C0 control character or DEL (tab, line feed and carriage
  return stay). Intake applies the same check to chat texts, which don't pass through a request
  schema; the reporter gets the usual "not a need" reply.
- **Database errors hide their values** (`hide_parameters=True`): the 500 handler logs a failed
  statement's error, and its bound values were the reporter's text and number.
- **A `security` job in CI**: pip-audit on both requirements files, `npm audit --omit=dev` (high
  and critical fail), gitleaks over the whole history and zizmor on the workflows, each in a minute
  or two. Workflows get `contents: read`, checkouts drop their token, and actions and service images
  are pinned to a commit SHA or a digest.

semgrep, bandit, trivy and an OWASP ZAP baseline stay manual, run at each audit (docs/security.md):
semgrep's registry packs and trivy's database downloads take longer than the rest of the job, and
ZAP needs a running build.

## Consequences

- A client that sends an extra field, or a control character, now gets a 422 where it used to be
  ignored or stored. The dashboard sends neither.
- A WhatsApp POST over 3 MiB is refused; Meta never sends one.
- The pins have to be moved on deliberately: the base image's digest, the actions' SHAs and the
  postgres digest. No Dependabot pull requests (they would list `dependabot[bot]` as a
  contributor): alerts only, and a session bumps what they flag (docs/security.md, "Keeping the
  pins current").
- A new request body must inherit `InputModel`, and so must any model nested in one:
  `test_request_bodies.py` walks the routes and fails on one that doesn't.

## Alternatives considered

- **Strip control characters instead of refusing them:** the stored text would differ from what was
  sent, and a reporter's redelivery would then conflict with its own first copy.
- **A limit in the proxy (Cloudflare, Render):** neither is configurable on the free plans, and the
  app would still trust whatever reached it.
- **Validating every string field by hand:** easy to miss one; a base class can't be forgotten
  silently, and every body already shares it.
