# Security

SamarthanSathi is a portfolio project: a public demo of crisis-request triage for Mumbai. Its
dashboard is at https://samarthansathi.krishcodes.dev and its API at
https://api.samarthansathi.krishcodes.dev. The demo's sign-in passwords are published on its
landing page on purpose, and its database is emptied and re-seeded every night, so nothing in it
lives more than about a day. It is not used for real emergencies.

How it is defended, and where each control is tested: [docs/security.md](docs/security.md).

## Reporting a vulnerability

Please report it privately, through GitHub: open
[a private vulnerability report](https://github.com/krishcodes-dev/SamarthanSathi/security/advisories/new)
(the repository's **Security** tab, then **Report a vulnerability**). Don't open a public issue.

Include what you found, how to reproduce it, and what it lets someone do. You can expect a first
answer within a week. Fixes go out as ordinary commits once they are ready, and you're credited in
the advisory if you'd like to be.

## In scope

- The code in this repository: the API (`backend/`), the dashboard (`frontend/`), the workflows
  (`.github/`) and the deployment files (`render.yaml`, `frontend/vercel.json`, the Dockerfile).
- The demo's API and dashboard, for problems you can show with a few requests: getting past a
  role, reading a phone number the API should mask, forging a Telegram or WhatsApp webhook,
  making a bot message someone who never wrote to it, injecting script into the dashboard, or a
  secret in the code or its history.

## Out of scope

- Signing in with the published demo passwords, and anything those accounts are meant to do
  (editing providers and resources, dispatching): that is the demo.
- Denial of service, load or volume testing, and automated scanners or fuzzers against the live
  demo. It runs on free tiers; please test against a local copy (the README says how).
- Social engineering, and anything about Render, Vercel, Neon, Cloudflare, Telegram or Meta
  themselves: report those to them.
- Reports from a scanner with no demonstrated impact, such as missing headers on a static file.
- Data you put into the demo yourself: it is public to anyone with the demo passwords until the
  nightly reset.
