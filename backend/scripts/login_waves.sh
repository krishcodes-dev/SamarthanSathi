#!/usr/bin/env bash
# The argon2 memory worst case (ADR 0027): waves of simultaneous logins against a running API
# container, printing the container's memory after each wave and its peak at the end.
#
#   scripts/login_waves.sh <base-url> <container> [waves] [logins-per-wave]
#
# The container must run with TRUSTED_PROXY_HOPS=1: each login claims its own address in
# X-Forwarded-For, so the per-IP login limit doesn't stop the waves. The demo dispatcher is exempt
# from the per-email limit (its password is published), so every login should get 200.
# Prints "wave N: <MiB>" lines and "peak: <MiB>"; exits 1 if any login isn't 200.
set -euo pipefail

BASE=${1:?base url}
CONTAINER=${2:?container name}
WAVES=${3:-3}
PER_WAVE=${4:-6}
BODY='{"email": "dispatcher@samarthansathi.demo", "password": "demo-dispatcher-2026"}' # pragma: allowlist secret
OUT=$(mktemp -d)

mib() { docker exec "$CONTAINER" cat "/sys/fs/cgroup/$1" | awk '{printf "%d", $1 / 1048576}'; }

for wave in $(seq "$WAVES"); do
    for i in $(seq "$PER_WAVE"); do
        curl -s -o /dev/null -w '%{http_code}\n' -X POST "$BASE/api/v1/auth/login" \
            -H 'Content-Type: application/json' -H "X-Forwarded-For: 198.51.100.$((wave * 10 + i))" \
            --data "$BODY" > "$OUT/$wave-$i" &
    done
    wait
    if [ "$(cat "$OUT"/"$wave"-* | grep -c '^200$')" != "$PER_WAVE" ]; then
        echo "wave $wave: not every login got 200:"; cat "$OUT"/"$wave"-*; exit 1
    fi
    echo "wave $wave: $(mib memory.current)"
done
echo "peak: $(mib memory.peak)"
