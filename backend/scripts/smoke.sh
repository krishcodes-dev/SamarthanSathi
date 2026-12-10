#!/usr/bin/env bash
# End-to-end smoke test of a running API: the dashboard's whole flow, once.
#   scripts/smoke.sh http://localhost:8000          (CI's docker job)
#   scripts/smoke.sh https://api.samarthansathi.krishcodes.dev (after a deploy; writes one demo request)
# Needs curl and jq. Exits non-zero on the first step that fails.
set -euo pipefail

BASE="${1:?usage: smoke.sh BASE_URL}"
API="$BASE/api/v1"
# Resolves from the local landmark table, so no geocoding call is needed.
TEXT="Medical emergency at Bandra Station, need ambulance immediately."

call() { # method path [json-body] -> prints the body; fails on a non-2xx status
  local method="$1" url="$2" body="${3:-}"
  curl --fail-with-body --silent --show-error --max-time 30 -X "$method" "$url" \
    -H 'Content-Type: application/json' ${body:+--data "$body"}
}
step() { echo "== $*" >&2; }

step "health"
call GET "$BASE/health" | jq -e '.status == "healthy"' >/dev/null

step "preview"
call POST "$API/requests/preview" "{\"raw_text\": \"$TEXT\"}" |
  jq -e '.extraction.need_type == "medical"' >/dev/null

step "submit"
REQUEST_ID=$(call POST "$API/requests/submit" "{\"raw_text\": \"$TEXT\"}" | jq -er '.id')

step "queue"
call GET "$API/requests/queue" | jq -e --arg id "$REQUEST_ID" 'any(.[]; .id == $id)' >/dev/null

step "matches"
RESOURCE_ID=$(call GET "$API/requests/$REQUEST_ID/matches" | jq -er '.matches[0].resource_id')

step "resource (read only)"
call GET "$API/resources/$RESOURCE_ID" |
  jq -e '.availability == "available" and (.provider_name | length > 0)' >/dev/null

step "dispatch"
call POST "$API/requests/$REQUEST_ID/dispatch/$RESOURCE_ID?quantity=1" |
  jq -e '.quantity_dispatched == 1 and .request_status == "fulfilled"' >/dev/null # one ambulance asked

step "dispatch history"
call GET "$API/requests/$REQUEST_ID/dispatches" | jq -e 'length == 1' >/dev/null

step "feedback (reporter and dispatcher)"
call POST "$API/feedback/user" "{\"request_id\": \"$REQUEST_ID\", \"is_correct\": true}" >/dev/null
call POST "$API/feedback/dispatcher" \
  "{\"request_id\": \"$REQUEST_ID\", \"extraction_rating\": 5, \"matching_rating\": 4}" >/dev/null

step "close"
call POST "$API/requests/$REQUEST_ID/status" '{"status": "closed"}' |
  jq -e '.status == "closed"' >/dev/null

echo "smoke test passed" >&2
