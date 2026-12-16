# Security

The threat model and the controls, with where each is tested. Written in the security audit
(Phase 9A, gameplan 9.5); how to report a problem is in [SECURITY.md](../SECURITY.md). Tests are
in `backend/tests/` unless they name the frontend.

## What is worth protecting

| Asset | Where it lives |
|---|---|
| Reporters' message text, phone numbers and chat ids | `crisis_requests`, `inbound_messages.sender`, `outbound_messages.recipient`; never in a response unmasked, never in a log (docs/privacy.md) |
| The demo's integrity | Requests, dispatches, stock, providers, the audit log. Anyone can sign in (the passwords are published), so the guard is the rate limits, the audit trail and the nightly reset |
| The free tier's availability | One Render instance with 512 MB (the spaCy model takes most of it), Neon's free compute |
| The secrets | `JWT_SECRET`, the Telegram bot token and webhook secret, the four WhatsApp settings, `DATABASE_URL`, and `DEMO_DATABASE_URL` in the GitHub environment `demo`, which only main can use: only in Render's and GitHub's settings, never in a file |

## Who might attack it

- An anonymous visitor, with the public routes and the status lookup.
- Anyone using the published demo passwords: being signed in is not trust.
- A malicious reporter on any channel (web, Telegram, WhatsApp).
- Someone forging Telegram's or Meta's webhook calls.
- A supply-chain attacker: a dependency, a base image or a GitHub Action.

## Entry points, by STRIDE

S spoofing, T tampering, R repudiation, I information disclosure, D denial of service, E elevation
of privilege.

| Entry point | Policy | Threats and the controls against them |
|---|---|---|
| `POST /requests/preview`, `POST /requests/submit` | public | **T** every body is validated: unknown fields and control characters refused, lengths bounded, the validator caps a message at 500 characters before spaCy runs. **I** the response masks phone numbers. **D** 30 and 10 a minute per IP, a 128 KiB body limit, the pipeline off the event loop |
| `GET /status/{code}` | public | **I** a status, when it changed and whether it was merged, nothing else. **S/D** 30 a minute per IP, which with 40 bits of code makes guessing hopeless (`services/reference_codes.py`) |
| `POST /feedback/user` | public | **T** an existing request id only, bounded text. **D** 10 a minute per IP |
| `POST /auth/login` | public | **S** argon2id (19 MiB, 2 passes), one verify even for an unknown email, the same answer for both; a disabled account only learns so with the right password. **D** 10 a minute per IP, 10 failures a minute per email, 2 hashing threads |
| `POST /auth/refresh`, `/auth/logout` | public, cookie | **S** a rotated refresh token, its reuse revoking the family; the cookie HttpOnly, Secure, SameSite=Lax, scoped to `/api/v1/auth`; the Origin must be the dashboard's (CSRF) |
| Staff reads and writes (`/requests/…`, `/resources`, `/providers`, `/auth/me`, `/stream`) | dispatcher | **E** a valid access token (HS256 pinned, `exp` required, 15 minutes). **R** every change writes an audit event with its actor. **I** masked text everywhere it is returned. **D** per-IP write limits; at most 100 streams |
| Provider and resource forms, `/audit` | admin | **E** the admin role, 403 for a dispatcher |
| `POST /channels/telegram/webhook` | public, secret | **S** the secret header, compared in constant time before the body is read. **T** replays and redeliveries are idempotent on the message id; an update more than 7 days old is ignored (ADR 0036). **D** 10 a minute per chat, the body limit. **I** replies are fixed texts; nothing typed is reflected |
| `GET`/`POST /channels/whatsapp/webhook` | public, signed | **S** the verify token (constant time, 10 a minute per IP); every POST's HMAC-SHA256 over the raw body, constant time, before parsing. **T** a replayed POST is a redelivery: nothing stored or sent twice; a message more than 7 days old is ignored (ADR 0036). **D** 10 a minute per sender, a 3 MiB body limit |
| The outbox (outbound messages) | internal | **S/T** a recipient only ever comes from the sender of an inbound message; no route takes one |
| The nightly reset (`demo-reset.yml`) | GitHub | **I** empties every table that holds personal data. **T** `DEMO_RESET_CONFIRM=yes` required; the database URL is a secret of the environment `demo` (main only, no deployment records), logged as host and database only; an empty one fails the run here |
| CI (`ci.yml`) | GitHub | **T/E** a read-only token, checkouts that drop it, actions pinned to commit SHAs and images to digests, no `pull_request_target`, no event data in a `run:` |

## Controls and their tests

| Control | Where | Tested by |
|---|---|---|
| One policy per route; the public and admin routes are exactly these | `api/policies.py` | `test_auth_policies.py → test_every_route_declares_exactly_one_policy`, `test_the_public_and_admin_routes_are_exactly_these`, `test_no_token_is_401` |
| Every public route is rate limited | `core/rate_limit.py` | `test_auth_policies.py → test_every_public_route_has_a_rate_limit_except_the_static_ones`; `test_deploy.py → test_write_routes_answer_429_with_the_error_contract` |
| The client address behind Render's three proxies; a forged X-Forwarded-For doesn't count | `core/rate_limit.py → client_ip` | `test_deploy.py → test_on_render_the_third_entry_from_the_right_counts`, `test_behind_one_proxy_the_rightmost_forwarded_address_counts` |
| JWT: algorithm pinned, claims required, expiry | `services/auth.py → decode_access_token` | `test_auth.py → test_a_bad_access_token_is_401` (alg none, wrong key, expired, no role), `test_an_access_token_expires_after_15_minutes` |
| Production refuses a short, missing or published signing key, and an insecure cookie | `core/config.py → check_production_auth` | `test_auth.py → test_production_refuses_to_start_without_a_real_jwt_secret`; CI's docker job |
| Refresh rotation, reuse detection, cookie flags, the Origin check | `api/routes/auth.py` | `test_auth.py → test_refresh_rotates_the_token`, `test_reusing_a_rotated_token_revokes_the_whole_family`, `test_the_refresh_cookie_attributes`, `test_refresh_and_logout_check_the_origin` |
| Login: one answer for a wrong password and an unknown email; disabled accounts; per-email limit | `api/routes/auth.py → login` | `test_auth.py → test_a_wrong_password_and_an_unknown_email_get_the_same_answer`, `test_a_disabled_user_cannot_sign_in`, `test_login_is_rate_limited_per_email` |
| The token goes in a header, never a URL | `frontend/src/utils/useLiveEvents.ts` | frontend `live.test.tsx → it opens the stream with the token in the header, never the URL` |
| After sign-in, `next` stays on this site | `frontend/src/auth/paths.ts → safeNext` | frontend `auth.test.tsx → the way back after login only leads into this site` (`//`, `/\`, tab, line break, `/.//`, `javascript:`, and hosts the URL parser rejects, such as `//[`, which fall back too), `a next the URL parser rejects still shows the sign-in form` |
| Request bodies: unknown fields and control characters refused; text bounded | `schemas/base.py → InputModel` | `test_security.py → test_a_control_character_in_any_body_is_a_422`, `test_an_unknown_field_is_refused`, `test_feedback_text_is_bounded`; `test_request_bodies.py → test_every_request_body_is_an_input_model` (nested models too) |
| A chat message with a control character gets a reply, not a retry loop | `services/intake.py → intake` | `test_security.py → test_a_chat_message_with_a_nul_is_refused_not_retried_forever` |
| Body size: 128 KiB, 3 MiB on the WhatsApp webhook | `core/body_limit.py` | `test_security.py → test_a_body_over_the_limit_is_a_413_before_it_is_read`, `test_a_body_without_a_length_is_counted_as_it_arrives`, `test_whatsapp_takes_metas_largest_payload_and_no_more` |
| A message is at most 500 characters before spaCy, and no regex backtracks on it | `services/validator.py` | measured in the audit: every pattern in masking, extraction and the log filter under 1 ms on 5000-character worst cases, the pipeline at most 50 ms |
| Telegram's secret, constant time, before the body | `api/routes/telegram.py` | `test_telegram.py → test_without_the_secret_it_is_401_and_nothing_is_stored` |
| WhatsApp's signature over the raw body, constant time, before parsing; the verify token | `services/whatsapp.py → signature_ok`, `verify_ok` | `test_whatsapp.py → test_a_missing_or_wrong_signature_is_401_and_stores_nothing`, `test_a_signature_over_another_serialisation_fails`, `test_the_right_verify_token_gets_the_challenge_back` |
| A redelivered or replayed message is stored and answered once | `services/intake.py`, `services/outbox.py → enqueue` | `test_intake.py → test_the_same_message_twice_makes_one_request`; `test_whatsapp.py → test_a_redelivery_sends_nothing`; `test_telegram.py → test_a_second_edit_or_a_redelivery_gets_no_second_reply` |
| A message more than 7 days old is ignored: nothing stored, no reply, only the channel logged | `services/conversation.py → too_old`, `MAX_INBOUND_AGE` | `test_telegram.py → test_an_update_older_than_the_cutoff_is_ignored`, `test_an_update_just_under_the_cutoff_is_handled`; `test_whatsapp.py → test_a_message_older_than_the_cutoff_is_ignored`, `test_a_message_just_under_the_cutoff_is_handled` |
| Per-sender limits on the chat channels | `services/conversation.py → over_limit` | `test_telegram.py → test_over_the_per_chat_limit_nothing_is_stored_and_one_reply_a_window`; `test_whatsapp.py → test_over_the_per_sender_limit_nothing_is_stored_and_one_reply_a_window` |
| Phone numbers masked in every response: message, contact, extracted place and count, staff text, labels | `schemas/crisis.py → MaskedRequest`, `MaskedNotes`; `services/audit.py → request_label` | `test_intake.py → test_the_reads_mask_phone_numbers`; `test_staff_text_masking.py`; `test_security.py → test_no_phone_number_in_any_field_of_a_request`, `test_a_request_label_masks_a_phone_number_in_its_place` |
| The status lookup returns nothing about the report | `api/routes/status.py` | `test_status_lookup.py → test_nothing_about_the_report_itself_is_returned`, `test_unknown_and_malformed_codes_get_one_generic_404` |
| The recipient is never returned | `schemas/crisis.py → OutboundMessageItem` | `test_telegram.py → test_the_request_page_lists_its_messages_without_the_recipient` |
| No secret, number, chat id or typed text in the logs; database errors hide their values | `utils/logger.py`, `core/database.py`, `services/telegram.py`, `services/geocoding.py` | `test_telegram.py → test_no_token_in_any_log_line_error_or_response`; `test_whatsapp.py → test_no_secret_reaches_a_log_a_reason_or_a_response`, `test_the_access_log_never_carries_the_verify_token`; `test_security.py → test_a_database_error_never_carries_the_statements_values`, `test_a_geocoder_failure_logs_neither_the_place_nor_geopys_message`, `test_a_telegram_conflict_logs_no_chat_id` <!-- pragma: allowlist secret --> |
| A 500 never shows its traceback | `main.py → unhandled_error` | `test_hardening.py → test_headers_on_an_unexpected_500`; `test_ops.py` |
| Security headers on the API; CORS for the dashboard only | `core/security_headers.py`, `main.py` | `test_hardening.py` |
| The dashboard's CSP stays strict; Permissions-Policy and COOP | `frontend/vercel.json` | `test_security.py → test_the_dashboard_headers_stay_strict` |
| A reporter's words never reach Leaflet as HTML; map tiles get our origin only (ADR 0038) | `components/LeafletMap.tsx`, `utils/map.ts` | `components/map.test.tsx` (an `<img onerror>` location shows as text; the tile referrer policy) |
| No markup or code from data in the dashboard | `frontend/eslint.config.js` | ESLint (pre-commit and CI) refuses `dangerouslySetInnerHTML`, `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `eval` and `new Function` |
| The geocoder can't be pointed elsewhere | `services/geocoding.py` | Nominatim's fixed host through geopy (parameters encoded), a 3 s timeout, one request a second; `test_geocoding.py`, and every test runs with the network blocked (`conftest.py`) |
| Every raw SQL statement is fixed text | `main.py`, `api/health.py` (`SELECT 1`), `reset_demo.py` (`TRUNCATE` of a constant list) | review; everything else goes through SQLAlchemy's bound parameters |
| The reset's secret comes from the environment `demo`; empty, the run fails | `.github/workflows/demo-reset.yml` | `test_deploy.py → test_the_reset_workflow_reads_its_secret_from_the_demo_environment`; zizmor (no ignore) |
| The nightly reset empties every table | `reset_demo.py → TABLES` | `test_deploy.py → test_the_reset_empties_every_table_the_app_has`, `test_the_reset_empties_a_row_in_every_table` |
| The image: a pinned base, a pinned model, non-root, no secrets or build tools | `backend/Dockerfile`, `.dockerignore`, `requirements.txt` | `test_security.py → test_the_image_and_the_model_are_pinned_by_hash`; CI's docker job (no setuptools or wheel left; production refuses to start without `JWT_SECRET`) |
| Dependencies, secrets in the history, the workflows | `.github/workflows/ci.yml → security`, `.gitleaks.toml` | CI: pip-audit, `npm audit --omit=dev --audit-level=high`, gitleaks, zizmor |

## Keeping the pins current

The base image, the spaCy model, the actions and the postgres image are pinned to a digest, a
hash or a commit SHA (ADR 0035), so nothing changes under the build by itself. They move only
when a session moves them, on purpose:

- **Debian fixes:** no `apt-get upgrade` in the Dockerfile; it would make the image depend on the
  day it was built. When `python:3.11-slim` ships the fixes, the base image's digest is moved to
  the new one, deliberately, and CI's docker job proves it.
- **No `.github/dependabot.yml`:** Dependabot's pull requests would put `dependabot[bot]` in the
  repository's Contributors list. Krish turns on Dependabot alerts only, and a session bumps
  whatever they flag, with the tests.
- **No hashed lock file for now:** `requirements.txt` pins every direct dependency to a version
  and the model to a hash; pip-audit in CI checks what those resolve to.

## Replays on the chat channels: what remains

A replay is only possible for someone who holds what Telegram or Meta proves itself with: the
webhook's secret header, or a body Meta signed. Within that:

- **The window that remains.** Intake makes a replayed message a redelivery, but the nightly reset
  empties `inbound_messages`, so a replay within 7 days after a reset creates the report again.
  The 7-day cutoff closes everything older. Full protection would need a record of message ids
  that outlives the reset; a demo doesn't need it (ADR 0036).
- **Telegram's secret header works like a password.** Telegram doesn't sign an update; it sends
  the secret back in `X-Telegram-Bot-Api-Secret-Token`, so anyone holding it can forge updates
  from any chat. It lives only in Render's settings. If it ever leaked, Krish would set a new one
  in Render and register it with Telegram's `setWebhook` (the API also does this at startup).
  That is the owner's step, not a session's.

## Checked at each audit, by hand

Not in CI, because each takes longer than the rest of the job or needs a running build (ADR 0035):

- semgrep with the registry packs for Python, TypeScript, React, secrets, Dockerfiles and GitHub
  Actions, and bandit on `backend/app`;
- trivy on the built image and on the repository's configuration;
- an OWASP ZAP baseline (passive) against a local production build of the dashboard, served with
  `vercel.json`'s headers, and against a local API.

The live demo only ever gets read-only checks: its headers, its TLS and a few GETs.
