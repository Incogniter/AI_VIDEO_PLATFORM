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
# Configuration
# ---------------------------------------------------------

PORT="${PORT:-10000}"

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
# Start FastAPI FIRST
# ---------------------------------------------------------

echo "Starting FastAPI..."

/opt/backend-venv/bin/uvicorn \
    app.main:app \
    --host 0.0.0.0 \
    --port "${PORT}" &

BACKEND_PID=$!

echo "FastAPI process started with PID ${BACKEND_PID}."
echo "Expected public port: ${PORT}"

# ---------------------------------------------------------
# Verify FastAPI process
# ---------------------------------------------------------

sleep 2

if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo "ERROR: FastAPI exited during startup."
    wait "${BACKEND_PID}" || true
    exit 1
fi

echo "FastAPI process is running."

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

SEARXNG_READY=0

for i in $(seq 1 60); do

    if curl -fsS \
        http://127.0.0.1:8080/ \
        >/dev/null 2>&1; then

        SEARXNG_READY=1
        break

    fi

    if ! kill -0 "${SEARXNG_PID}" 2>/dev/null; then
        echo "WARNING: SearXNG exited during startup."
        break
    fi

    if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
        echo "ERROR: FastAPI exited unexpectedly."
        wait "${BACKEND_PID}" || true
        exit 1
    fi

    sleep 1

done

if [[ "${SEARXNG_READY}" -eq 1 ]]; then
    echo "SearXNG is ready on 127.0.0.1:8080."
else
    echo "WARNING: SearXNG did not become ready within 60 seconds."
    echo "FastAPI will remain available."
fi

# ---------------------------------------------------------
# Monitor both processes
# ---------------------------------------------------------

echo "========================================"
echo "JobPilot MW startup completed."
echo "FastAPI: 0.0.0.0:${PORT}"
echo "SearXNG: 127.0.0.1:8080"
echo "========================================"

set +e

if [[ "${SEARXNG_READY}" -eq 1 ]]; then
    wait -n "${BACKEND_PID}" "${SEARXNG_PID}"
else
    wait "${BACKEND_PID}"
fi

EXIT_CODE=$?

set -e

echo "ERROR: A MW process exited (code: ${EXIT_CODE})."

exit 1
```