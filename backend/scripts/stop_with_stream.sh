#!/usr/bin/env bash
# A stop with a live stream open (ADR 0028 amendment): uvicorn's graceful shutdown must end the
# stream and exit on its own within its grace, not wait for the stream and get docker's SIGKILL.
#
#   scripts/stop_with_stream.sh <base-url> <container> <grace-seconds> <margin-seconds>
#
# Opens a stream as the demo dispatcher (the container needs TRUSTED_PROXY_HOPS=1, as in
# login_waves.sh), runs `docker stop` with a timeout far past the grace, and prints
# "stopped in: <s>", "exit code: <n>" and "stream ended: yes|no". Exits 1 unless the container
# exited by itself (not 137) within grace + margin and the stream ended.
set -euo pipefail

BASE=${1:?base url}
CONTAINER=${2:?container name}
GRACE=${3:?grace seconds}
MARGIN=${4:?margin seconds}
# docker stop's own SIGKILL deadline: far past the grace, so a stop within the grace is uvicorn's.
DOCKER_STOP_TIMEOUT=60
BODY='{"email": "dispatcher@samarthansathi.demo", "password": "demo-dispatcher-2026"}' # pragma: allowlist secret
OUT=$(mktemp)

TOKEN=$(curl -sf -X POST "$BASE/api/v1/auth/login" -H 'Content-Type: application/json' \
    -H 'X-Forwarded-For: 198.51.100.250' --data "$BODY" |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["access_token"])')
curl -sN --max-time $((DOCKER_STOP_TIMEOUT + 30)) -H "Authorization: Bearer $TOKEN" \
    "$BASE/api/v1/stream" > "$OUT" 2>/dev/null &
STREAM=$!
for _ in $(seq 50); do grep -q '^: connected' "$OUT" && break; sleep 0.1; done
grep -q '^: connected' "$OUT" || { echo "the stream never opened"; exit 1; }

start=$(python3 -c 'import time; print(time.time())')
docker stop -t "$DOCKER_STOP_TIMEOUT" "$CONTAINER" > /dev/null
stopped=$(python3 -c "import time; print(f'{time.time() - $start:.1f}')")
code=$(docker inspect "$CONTAINER" --format '{{.State.ExitCode}}')
# The stream's curl ends when the server closes it; give it a moment after the exit.
ended=no
for _ in $(seq 20); do kill -0 "$STREAM" 2>/dev/null || { ended=yes; break; }; sleep 0.1; done
kill "$STREAM" 2>/dev/null || true

echo "stopped in: $stopped s (grace $GRACE s, margin $MARGIN s)"
echo "exit code: $code"
echo "stream ended: $ended"
python3 -c "import sys; sys.exit(0 if $stopped <= $GRACE + $MARGIN else 1)"
test "$code" != 137 && test "$ended" = yes
