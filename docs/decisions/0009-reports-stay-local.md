# 0009. Audit and phase reports stay out of git

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** D9

## Context

The investigation report, the earlier audit and the per-phase reports list weaknesses and likely
interview questions. The repository is public and goes on job applications.

## Decision

Keep all such reports in `.reports/`, which is gitignored. Nothing in `.reports/` is ever committed.

## Consequences

- Reports exist only on the local machine; back them up separately if needed.
- Docs in `docs/` must stand on their own and not link into `.reports/`.

## Alternatives considered

- **Commit reports to a private branch or repo:** possible later; adds overhead now.
- **Commit them publicly:** exposes an interview-prep list.
