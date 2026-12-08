# 0013. Idempotent seed with deterministic ids

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** Phase 1 (step 1.5), O4

## Context

`seed_resources.py` inserted the 33 demo resources with random `uuid4` ids and skipped any whose
`provider_name` already existed, one SELECT per row. It never created tables. The ids changed on
every fresh database, so a demo link or test that referred to a resource id couldn't survive a
reset. Phase 5 plans a nightly demo reset.

## Decision

- Each demo resource's id is `uuid5(SEED_NAMESPACE, provider_name)`, where `SEED_NAMESPACE` is a
  fixed UUID constant in `seed_resources.py`. The same provider always gets the same id on every
  database.
- The seed is one `INSERT … ON CONFLICT (id) DO UPDATE` for all rows. Re-running resets the demo
  resources to their seed values, including stock and `availability_status`, and doesn't touch
  other rows.
- The seed assumes the schema exists (`make db-migrate` first) and fails if two entries share a
  provider name.

## Consequences

- Running the seed any number of times leaves 33 demo resources (verified twice in a row).
- Re-seeding after dispatches restores stock. That's the intended reset behaviour, but it means
  `make db-seed` is not a no-op on a database that has been used.
- Renaming a provider in `RESOURCES` creates a new id; the old row stays until a reset.

## Alternatives considered

- **`ON CONFLICT DO NOTHING`:** preserves used stock, but can't restore demo data without a full
  reset.
- **Unique constraint on `provider_name` as the conflict key:** real providers can share names, so
  this would constrain the schema for the sake of demo data.
- **Random ids with a lookup by name:** what it did before; ids not stable across databases.
