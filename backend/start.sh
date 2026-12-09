#!/bin/bash

set -Eeuo pipefail

echo "========================================"
echo "Starting JobPilot MW"
echo "========================================"

# ---------------------------------------------------------
# Configure SearXNG secret
# ---------------------------------------------------------

export SEARXNG_SECRET="${SEARXNG_SECRET_KEY:-${SEARXNG_SECRET:-$(/opt/backend-venv/bin/python -c 'import secrets; print(secrets.token_hex(32))')}}"

echo "Configuring SearXNG..."

sed -i \
    "s|replace-this-at-startup|${SEARXNG_SECRET}|g" \
    /etc/searxng/settings.yml

# ---------------------------------------------------------
# Start SearXNG
# ---------------------------------------------------------

echo "Starting SearXNG..."

export GRANIAN_INTERFACE=wsgi
export GRANIAN_HOST=127.0.0.1
export GRANIAN_PORT=8080
export GRANIAN_BLOCKING_THREADS=4

/opt/searxng-venv/bin/granian searx.webapp:app &

SEARXNG_PID=$!

BACKEND_PID=""

cleanup() {
    echo "Shutting down MW processes..."

    if [[ -n "${BACKEND_PID}" ]]; then
        kill "${BACKEND_PID}" 2>/dev/null || true
    fi

    kill "${SEARXNG_PID}" 2>/dev/null || true

    wait || true
}

trap cleanup SIGTERM SIGINT

# ---------------------------------------------------------
# Wait for SearXNG readiness
# ---------------------------------------------------------

READY=0

for i in $(seq 1 60); do

    if curl -fsS \
        http://127.0.0.1:8080/ \
        >/dev/null 2>&1; then

        READY=1
        break

    fi

    if ! kill -0 "${SEARXNG_PID}" 2>/dev/null; then
        echo "ERROR: SearXNG exited during startup."
        exit 1
    fi

    sleep 1

done

if [[ "${READY}" -ne 1 ]]; then
    echo "ERROR: SearXNG failed to become ready."
    exit 1
fi

echo "SearXNG is ready."

# ---------------------------------------------------------
# Start FastAPI
# ---------------------------------------------------------

echo "Starting FastAPI..."

/opt/backend-venv/bin/uvicorn \
    app.main:app \
    --host 0.0.0.0 \
    --port "${PORT:-8000}" &

BACKEND_PID=$!

echo "FastAPI started."
echo "JobPilot MW startup completed."

# ---------------------------------------------------------
# Monitor both processes
# ---------------------------------------------------------

wait -n "${BACKEND_PID}" "${SEARXNG_PID}"

echo "ERROR: One of the MW processes exited."

cleanup

exit 1