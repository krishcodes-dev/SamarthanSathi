# 0029. Verified TLS to the database

- **Status:** Accepted
- **Date:** 2026-12-11
- **Gameplan ref:** Phase 7.4 (the known gap since 5A)

## Context

Neon gives a URL ending in `?sslmode=require&channel_binding=require`. `sslmode=require` encrypts
but checks nothing: any server, any certificate. Since Phase 5A the app passed it on as asyncpg's
`ssl=require` (same meaning) and dropped `channel_binding`, which asyncpg doesn't know. So the
connection was encrypted but neither the certificate nor the host was verified; that was listed as
a known gap.

Two drivers connect: asyncpg (the app and the nightly reset's data work) and psycopg2/libpq
(Alembic: the migration at container start and in the reset). The psycopg2-binary wheel brings its
own libpq (16.0) and its own OpenSSL. Measured in python:3.11-slim: that OpenSSL's default CA paths
are `/host/tmp/libpq.build/cert.pem` and `…/certs`, left from building the wheel, which don't exist.
So libpq's `sslrootcert=system` would find no CAs and refuse every connection.

## Decision

Whenever the URL asks for TLS (`sslmode`/`ssl` is `require`, `verify-ca` or `verify-full`), both
drivers verify in full, whatever the URL says:

- **asyncpg:** `asyncpg_engine_args` removes `ssl` from the URL and passes
  `ssl.create_default_context(cafile=ca_bundle())` in `connect_args`: certificate chain and host
  name checked (`CERT_REQUIRED`, `check_hostname`).
- **libpq:** `to_psycopg2_url` sets `sslmode=verify-full`, `sslrootcert=<ca_bundle()>`, and
  `channel_binding=require` (libpq 11 and later; the wheel has 16).
- **One CA file for both:** `ca_bundle()` is `SSL_CERT_FILE` if set, else
  `/etc/ssl/certs/ca-certificates.crt` (Debian's and Ubuntu's ca-certificates: the API image and the
  GitHub runner), else Python's default CA file. None of them: a RuntimeError, so nothing connects
  unverified. The Dockerfile fails the build if the bundle is missing from the image.
- `disable`, `allow`, `prefer` and no `sslmode` pass through unchanged: the local and CI databases
  have no TLS.

**How production ends up verified.** Render's `DATABASE_URL` is Neon's URL as given (`require`).
The container's first command is `alembic upgrade head`, over libpq with verify-full; then uvicorn
starts, and its engine uses the verifying context. If verification fails (a wrong certificate, a
missing CA bundle), the migration step fails first, the container exits, and Render keeps serving
the previous version. The nightly reset runs the same code on the GitHub runner.

**Proof without touching Neon.** `scripts/check_db_tls.py` runs in CI on the runner and inside the
image, against a throwaway PostgreSQL with a self-signed certificate (`scripts/tls_postgres.sh`):
plain `require` connects (the control); both drivers, configured by the app's code, refuse it; the
same CA bundle verifies a real public certificate chain; and with that self-signed certificate
trusted through `SSL_CERT_FILE`, both drivers connect under verify-full. Locally, a trusted
certificate for another host name was refused too (`does not match host name`).

## Consequences

- A compromised network path or a spoofed host can no longer take the database connection.
- asyncpg has no channel binding (no SCRAM-SHA-256-PLUS); its connection is verified TLS, which
  already binds it to the right server. libpq's has both.
- If Neon ever presented a certificate the system bundle doesn't trust, the deploy would stop at
  the migration, visibly, and the old version would keep serving.
- The first live check after the deploy: `/health` says the database is connected.

## Alternatives considered

- **`sslrootcert=system`:** what libpq 16 offers for this, but it uses the wheel's own OpenSSL
  paths, which don't exist in the image (measured above).
- **Bundling Neon's CA, or certifi:** another file to keep current; the system bundle is updated
  with the base image.
- **Requiring `verify-full` in the URL:** relies on whoever sets `DATABASE_URL` remembering to edit
  Neon's string; upgrading `require` in code can't be forgotten.
