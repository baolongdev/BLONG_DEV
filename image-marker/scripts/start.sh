#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."

PORT=${PORT:-3000}
PROXY_PORT=${PROXY_PORT:-3443}

echo "[start] Starting Next.js dev on :$PORT ..."
node scripts/copy-opencv.mjs
npx next dev -p "$PORT" &
NEXT_PID=$!

sleep 3

echo "[start] Starting HTTPS proxy :$PROXY_PORT → :$PORT ..."
node scripts/https-proxy.mjs &
PROXY_PID=$!

echo ""
echo "=========================================="
echo "  Access via Tailscale:"
echo "    https://100.89.134.15:$PROXY_PORT"
echo ""
echo "  Local access:"
echo "    http://localhost:$PORT"
echo "=========================================="
echo ""

wait $NEXT_PID $PROXY_PID
