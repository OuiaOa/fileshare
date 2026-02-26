#!/bin/bash
set -e

PROJECT_DIR="/a0/usr/projects/file_transfer_tool"
APP_DIR="$PROJECT_DIR/app"
LOG_DIR="$PROJECT_DIR/logs"
UPLOAD_DIR="${UPLOAD_FOLDER:-/vmdata/Uploads}"
CHOWN_UID="${CHOWN_UID:-1000}"
CHOWN_GID="${CHOWN_GID:-1000}"

mkdir -p "$LOG_DIR" "$UPLOAD_DIR"

echo "================================================"
echo "  FileShare - Starting Up"
echo "================================================"

# Kill existing
pkill -f "gunicorn.*app:app" 2>/dev/null || true
pkill -f "cloudflared tunnel" 2>/dev/null || true
sleep 1

echo "[1/2] Starting web server..."
cd "$APP_DIR"
UPLOAD_FOLDER="$UPLOAD_DIR" CHOWN_UID="$CHOWN_UID" CHOWN_GID="$CHOWN_GID" \
gunicorn app:app \
  --bind 0.0.0.0:5000 \
  --workers 4 \
  --worker-class gthread \
  --threads 4 \
  --timeout 3600 \
  --keep-alive 300 \
  --daemon \
  --access-logfile /dev/null \
  --error-logfile "$LOG_DIR/gunicorn.log" \
  --log-level error \
  --pid "$LOG_DIR/gunicorn.pid"

sleep 2
curl -sf http://localhost:5000/health > /dev/null || { echo "ERROR: web server failed"; exit 1; }
echo "    Web server running on http://localhost:5000"

echo "[2/2] Starting Cloudflare tunnel..."
cloudflared tunnel --url http://127.0.0.1:5000 --no-autoupdate \
  > "$LOG_DIR/cloudflared.log" 2>&1 &
echo $! > "$LOG_DIR/cloudflared.pid"

for i in $(seq 1 30); do
  URL=$(grep -o 'https://[a-zA-Z0-9-]*\.trycloudflare\.com' "$LOG_DIR/cloudflared.log" 2>/dev/null | head -1)
  [ -n "$URL" ] && break; sleep 1
done

echo ""
echo "================================================"
if [ -n "$URL" ]; then
  echo "  SUCCESS! Your upload URL is:"
  echo ""
  echo "  $URL"
  echo ""
  echo "  Files saved to: $UPLOAD_DIR"
else
  echo "  Tunnel URL not found - check $LOG_DIR/cloudflared.log"
fi
echo "================================================"
echo ""
echo "Stop: $PROJECT_DIR/stop.sh"
