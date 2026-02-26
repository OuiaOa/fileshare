#!/bin/bash
set -e

echo "================================================"
echo "  FileShare - Starting..."
echo "================================================"

echo "[1/2] Starting web server on port 5000..."
gunicorn app:app \
  --bind 0.0.0.0:5000 \
  --workers 4 \
  --worker-class gthread \
  --threads 4 \
  --timeout 3600 \
  --keep-alive 300 \
  --access-logfile /dev/null \
  --error-logfile /dev/stderr \
  --log-level error &
GUNICORN_PID=$!

sleep 3
if ! kill -0 $GUNICORN_PID 2>/dev/null; then
  echo "ERROR: gunicorn failed to start"; exit 1
fi
echo "    Web server running"

echo "[2/2] Starting Cloudflare tunnel..."
cloudflared tunnel --url http://127.0.0.1:5000 --no-autoupdate 2>&1 | tee /tmp/cf.log &

# Wait for tunnel URL
for i in $(seq 1 30); do
  URL=$(grep -o 'https://[a-zA-Z0-9-]*\.trycloudflare\.com' /tmp/cf.log 2>/dev/null | head -1)
  [ -n "$URL" ] && break
  sleep 1
done

echo ""
echo "================================================"
if [ -n "$URL" ]; then
  echo "  Your URL: $URL"
  echo ""
  echo "  Share this link to receive files."
else
  echo "  Tunnel URL not found - check logs"
fi
echo "================================================"

wait $GUNICORN_PID
