```bash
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

SEARXNG_SECRET="${SEARXNG_SECRET}" \
/opt/backend-venv/bin/python - <<'PY'
import os
from pathlib import Path

path = Path("/etc/searxng/settings.yml")

content = path.read_text()

content = content.replace(
    "replace-this-at-startup",
    os.environ["SEARXNG_SECRET"]
)

path.write_text(content)
PY

# ---------------------------------------------------------
# Process IDs
# ---------------------------------------------------------

SEARXNG_PID=""
BACKEND_PID=""

# ---------------------------------------------------------
# Cleanup
# ---------------------------------------------------------

cleanup() {
    echo "========================================"
    echo "Shutting down MW processes..."
    echo "========================================"

    trap - EXIT SIGTERM SIGINT

    if [[ -n "${BACKEND_PID}" ]] && kill -0 "${BACKEND_PID}" 2>/dev/null; then
        kill "${BACKEND_PID}" 2>/dev/null || true
    fi

    if [[ -n "${SEARXNG_PID}" ]] && kill -0 "${SEARXNG_PID}" 2>/dev/null; then
        kill "${SEARXNG_PID}" 2>/dev/null || true
    fi

    wait 2>/dev/null || true
}

trap cleanup EXIT
trap 'exit 143' SIGTERM
trap 'exit 130' SIGINT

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

# ---------------------------------------------------------
# Wait for SearXNG readiness
# ---------------------------------------------------------

echo "Waiting for SearXNG..."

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
        wait "${SEARXNG_PID}" || true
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

PORT="${PORT:-8000}"

/opt/backend-venv/bin/uvicorn \
    app.main:app \
    --host 0.0.0.0 \
    --port "${PORT}" &

BACKEND_PID=$!

sleep 2

if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo "ERROR: FastAPI exited during startup."
    wait "${BACKEND_PID}" || true
    exit 1
fi

echo "FastAPI is running on port ${PORT}."
echo "SearXNG is running on port 8080."

# ---------------------------------------------------------
# Monitor both processes
# ---------------------------------------------------------

echo "========================================"
echo "JobPilot MW startup completed."
echo "========================================"

set +e

wait -n "${BACKEND_PID}" "${SEARXNG_PID}"

EXIT_CODE=$?

set -e

echo "ERROR: A MW process exited (code: ${EXIT_CODE})."

exit 1
```