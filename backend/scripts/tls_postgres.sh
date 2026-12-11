#!/usr/bin/env bash
# A throwaway PostgreSQL that speaks TLS with a self-signed certificate for localhost, for
# scripts/check_db_tls.py in CI (ADR 0029). Never Neon, never a real database.
#
#   scripts/tls_postgres.sh <port> <cert-dir>
#
# Writes <cert-dir>/server.crt and server.key, starts the container "pgtls" on <port> (password
# "tlstest"), and waits until it accepts connections.
set -euo pipefail

PORT=${1:?port}
DIR=${2:?cert dir}
mkdir -p "$DIR"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
    -addext "subjectAltName=DNS:localhost" \
    -keyout "$DIR/server.key" -out "$DIR/server.crt" 2>/dev/null
chmod 644 "$DIR/server.crt"

docker rm -f pgtls >/dev/null 2>&1 || true
# The key must belong to the postgres user and be private, so it is copied in, not used in place.
docker run -d --name pgtls -p "$PORT:5432" -e POSTGRES_PASSWORD=tlstest -v "$DIR:/certs:ro" \
    postgres:18-alpine sh -c 'cp /certs/server.* /tmp/ && chown postgres /tmp/server.* \
        && chmod 600 /tmp/server.key && exec docker-entrypoint.sh postgres \
        -c ssl=on -c ssl_cert_file=/tmp/server.crt -c ssl_key_file=/tmp/server.key' >/dev/null
for _ in $(seq 30); do
    # Ready only once the server restarts after initdb and listens on TCP.
    if docker exec pgtls pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; then exit 0; fi
    sleep 1
done
docker logs pgtls
exit 1
