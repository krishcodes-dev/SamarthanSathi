#!/usr/bin/env bash
# End-to-end smoke test of a running API: the dashboard's whole flow, once, signed in as the demo
# dispatcher (and as the demo admin for the resource step, which adds a unit and takes it away).
#   scripts/smoke.sh http://localhost:8000          (CI's docker job)
#   scripts/smoke.sh https://api.samarthansathi.krishcodes.dev (after a deploy; writes one demo request)
# Needs curl and jq. Exits non-zero on the first step that fails.
set -euo pipefail

BASE="${1:?usage: smoke.sh BASE_URL}"
API="$BASE/api/v1"
# Resolves from the local landmark table, so no geocoding call is needed.
TEXT="Medical emergency at Bandra Station, need ambulance immediately."
# The seeded demo accounts (backend/seed_resources.py). Published on the landing page on purpose.
DISPATCHER='{"email": "dispatcher@samarthansathi.demo", "password": "demo-dispatcher-2026"}' # pragma: allowlist secret
ADMIN='{"email": "admin@samarthansathi.demo", "password": "demo-admin-2026"}' # pragma: allowlist secret
TOKEN="" # the access token `call` sends, when set

call() { # method path [json-body] -> prints the body; fails on a non-2xx status
  local method="$1" url="$2" body="${3:-}"
  curl --fail-with-body --silent --show-error --max-time 30 -X "$method" "$url" \
    -H 'Content-Type: application/json' ${TOKEN:+-H "Authorization: Bearer $TOKEN"} \
    ${body:+--data "$body"}
}
status_of() { # method path [json-body] -> prints only the HTTP status
  local method="$1" url="$2" body="${3:-}"
  curl --silent --output /dev/null --write-out '%{http_code}' --max-time 30 -X "$method" "$url" \
    -H 'Content-Type: application/json' ${TOKEN:+-H "Authorization: Bearer $TOKEN"} \
    ${body:+--data "$body"}
}
login() { call POST "$API/auth/login" "$1" | jq -er '.access_token'; }
step() { echo "== $*" >&2; }

step "health"
call GET "$BASE/health" | jq -e '.status == "healthy"' >/dev/null

step "no token: the queue is 401"
test "$(status_of GET "$API/requests/queue")" = 401

step "preview"
call POST "$API/requests/preview" "{\"raw_text\": \"$TEXT\"}" |
  jq -e '.extraction.need_type == "medical"' >/dev/null

step "submit (public: no actions offered)"
SUBMITTED=$(call POST "$API/requests/submit" "{\"raw_text\": \"$TEXT\"}")
echo "$SUBMITTED" | jq -e '.allowed_actions == []' >/dev/null
REQUEST_ID=$(echo "$SUBMITTED" | jq -er '.id')

step "login (demo dispatcher)"
TOKEN=$(login "$DISPATCHER")

step "queue"
call GET "$API/requests/queue" | jq -e --arg id "$REQUEST_ID" 'any(.[]; .id == $id)' >/dev/null

step "matches"
RESOURCE_ID=$(call GET "$API/requests/$REQUEST_ID/matches" | jq -er '.matches[0].resource_id')

step "a dispatcher can't change stock (403)"
test "$(status_of POST "$API/resources/$RESOURCE_ID/stock" '{"change": 1, "reason": "smoke"}')" = 403

step "resource, as the demo admin: read, add one unit, take it away again"
DISPATCHER_TOKEN=$TOKEN
TOKEN=$(login "$ADMIN")
STOCK=$(call GET "$API/resources/$RESOURCE_ID" |
  jq -er 'select(.availability == "available" and (.provider_name | length > 0)) | .quantity_available')
call POST "$API/resources/$RESOURCE_ID/stock" '{"change": 1, "reason": "smoke test"}' |
  jq -e --argjson n "$STOCK" '.quantity_available == $n + 1' >/dev/null
call POST "$API/resources/$RESOURCE_ID/stock" '{"change": -1, "reason": "smoke test: undo"}' |
  jq -e --argjson n "$STOCK" '.quantity_available == $n' >/dev/null
TOKEN=$DISPATCHER_TOKEN

step "dispatch"
call POST "$API/requests/$REQUEST_ID/dispatch/$RESOURCE_ID?quantity=1" |
  jq -e '.quantity_dispatched == 1 and .request_status == "fulfilled"' >/dev/null # one ambulance asked

step "dispatch history"
call GET "$API/requests/$REQUEST_ID/dispatches" | jq -e 'length == 1' >/dev/null

step "feedback (reporter and dispatcher)"
TOKEN="" call POST "$API/feedback/user" "{\"request_id\": \"$REQUEST_ID\", \"is_correct\": true}" >/dev/null
call POST "$API/feedback/dispatcher" \
  "{\"request_id\": \"$REQUEST_ID\", \"extraction_rating\": 5, \"matching_rating\": 4}" >/dev/null

step "close"
call POST "$API/requests/$REQUEST_ID/status" '{"status": "closed"}' |
  jq -e '.status == "closed"' >/dev/null

echo "smoke test passed" >&2
