#!/bin/bash

set -Eeuo pipefail

echo "Starting JobPilot MW..."

export SEARXNG_SECRET="${SEARXNG_SECRET:-$(python3 -c 'import secrets; print(secrets.token_hex(32))')}"

sed -i "s/replace-this-at-startup/${SEARXNG_SECRET}/" \
    /etc/searxng/settings.yml

# Discover the Granian executable in the official image.
GRANIAN_BIN="$(find / -type f -name granian -perm /111 2>/dev/null | head -n 1)"

if [ -z "${GRANIAN_BIN}" ]; then
    echo "ERROR: Granian executable not found."
    exit 1
fi

echo "Granian executable: ${GRANIAN_BIN}"

# Start SearXNG.
"${GRANIAN_BIN}" \
    --interface wsgi \
    --host 127.0.0.1 \
    --port 8080 \
    searx.webapp:app &

SEARXNG_PID=$!

cleanup() {
    kill "${BACKEND_PID:-}" 2>/dev/null || true
    kill "${SEARXNG_PID:-}" 2>/dev/null || true
    wait || true
}

trap cleanup SIGTERM SIGINT

# Wait for SearXNG.
READY=0

for i in $(seq 1 40); do
    if curl -fsS "http://127.0.0.1:8080/" >/dev/null 2>&1; then
        READY=1
        break
    fi

    if ! kill -0 "${SEARXNG_PID}" 2>/dev/null; then
        echo "ERROR: SearXNG exited during startup."
        exit 1
    fi

    sleep 1
done

if [ "${READY}" -ne 1 ]; then
    echo "ERROR: SearXNG did not become ready."
    exit 1
fi

echo "SearXNG is ready."

# Start the existing FastAPI application.
uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "${PORT:-8000}" &

BACKEND_PID=$!

echo "FastAPI started."

wait -n "${BACKEND_PID}" "${SEARXNG_PID}"

echo "A process exited. Shutting down."
cleanup