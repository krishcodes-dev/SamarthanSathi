# 0003. Filter and sort fields are real indexed columns

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** D3, Phase 1

## Context

Extraction and urgency results are stored as JSON blobs on `crisis_requests`. The queue sorts by
`CAST(json_extract(urgency_analysis, '$.score') AS INTEGER)` (`backend/app/api/routes/requests.py`),
which only exists in SQLite, can't use an index, and sits inside a `try/except` that can never catch
the execute-time error. Matching needs `need_type`, `latitude` and `longitude`, also read from JSON.

## Decision

Anything we filter or sort on becomes a typed, indexed column on `crisis_requests`:
`urgency_score`, `urgency_level`, `need_type`, `latitude`, `longitude`, written on submit. JSON
stays only for explanation payloads (reasoning lists, confidences, alternatives).

## Consequences

- The queue query is portable SQL and can use an index on (`status`, `urgency_score`).
- Values are duplicated between columns and the JSON payload; submit must write both consistently.
- The `json_extract` block and its fallback are deleted.

## Alternatives considered

- **PostgreSQL JSONB expression index** on `(urgency_analysis->>'score')::int`: works, but hides the
  schema in JSON and keeps the cast logic in queries.
- **Sort in Python:** loads the whole table; doesn't scale and breaks `LIMIT`.
