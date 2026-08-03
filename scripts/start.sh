#!/bin/bash
# Hermes Live Gateway - Startup Script

set -euo pipefail

HERMES_LIVE_DIR="/home/ubuntu/hermes-live"
cd "$HERMES_LIVE_DIR"

# Load environment
if [ -f ".env" ]; then
    export $(grep -v '^#' .env | xargs)
fi

# Defaults
export HERMES_LIVE_HOST="${HERMES_LIVE_HOST:-127.0.0.1}"
export HERMES_LIVE_PORT="${HERMES_LIVE_PORT:-8643}"
export HERMES_API_URL="${HERMES_API_URL:-http://127.0.0.1:8642}"
export HERMES_API_KEY="${HERMES_API_KEY:-}"
export HERMES_LIVE_TOKEN="${HERMES_LIVE_TOKEN:-}"

echo "Starting Hermes Live Gateway..."
echo "  Host: $HERMES_LIVE_HOST"
echo "  Port: $HERMES_LIVE_PORT"
echo "  Hermes API: $HERMES_API_URL"
echo "  Auth: ${HERMES_LIVE_TOKEN:+enabled}"

# Run
exec python3 -m gateway.main