#!/usr/bin/env bash
# Every live stream open at once (ADR 0028): MAX_STREAMS streams as the demo dispatcher, held open
# through a heartbeat, then one more, which must get 503. Prints the container's memory with every
# stream open and its peak.
#
#   scripts/stream_load.sh <base-url> <container> <streams>
#
# Run it against a container started with TRUSTED_PROXY_HOPS=1 (the login claims its own address
# in X-Forwarded-For, as in login_waves.sh). Prints "open: <MiB>" and "peak: <MiB>"; exits 1 if a
# stream didn't open, missed its heartbeat, or the extra stream wasn't refused.
set -euo pipefail

BASE=${1:?base url}
CONTAINER=${2:?container name}
STREAMS=${3:?number of streams}
# Longer than the server's 25 s heartbeat, so every stream has sent one.
HOLD_SECONDS=30
BODY='{"email": "dispatcher@samarthansathi.demo", "password": "demo-dispatcher-2026"}' # pragma: allowlist secret
OUT=$(mktemp -d)

mib() { docker exec "$CONTAINER" cat "/sys/fs/cgroup/$1" | awk '{printf "%d", $1 / 1048576}'; }

TOKEN=$(curl -sf -X POST "$BASE/api/v1/auth/login" -H 'Content-Type: application/json' \
    -H 'X-Forwarded-For: 198.51.100.200' --data "$BODY" |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["access_token"])')

for i in $(seq "$STREAMS"); do
    curl -sN --max-time $((HOLD_SECONDS + 15)) -H "Authorization: Bearer $TOKEN" \
        "$BASE/api/v1/stream" > "$OUT/$i" 2>/dev/null &
done
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
sleep "$HOLD_SECONDS"

opened=$(grep -l '^: connected' "$OUT"/* | wc -l | tr -d ' ')
beat=$(grep -l '^: heartbeat' "$OUT"/* | wc -l | tr -d ' ')
echo "streams: $opened open, $beat with a heartbeat (of $STREAMS)"
echo "open: $(mib memory.current)"
extra=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 -H "Authorization: Bearer $TOKEN" \
    "$BASE/api/v1/stream" || true)
echo "one more: $extra"
echo "peak: $(mib memory.peak)"
test "$opened" = "$STREAMS" && test "$beat" = "$STREAMS" && test "$extra" = "503"
