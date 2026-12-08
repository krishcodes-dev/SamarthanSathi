# 0011. Simplify before extending

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** D11

## Context

The scoring code is full of unexplained constants (for example +70 for a life-threatening keyword
while a comment says +50, understatement bonuses of 15, 10 and 12, a 0.7 fallback threshold).
There is also duplication (two health routers, two validators, two UUID types, location resolved
twice) and dead code. Every line has to be explainable in an interview.

## Decision

Before adding features to an area, simplify it. Every magic number either becomes a named constant
with a one-line reason (and a test) or is removed. Dead and duplicate code is deleted rather than
worked around.

## Consequences

- Some behaviour changes when constants are removed; Phase 4's eval set measures the effect.
- CLAUDE.md encodes the rule for future sessions.

## Alternatives considered

- **Extend the existing code as-is:** faster at first, but grows the parts that are hardest to defend.
