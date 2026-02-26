#!/bin/bash
echo "Stopping File Transfer Tool..."
pkill -f "gunicorn.*app:app" 2>/dev/null && echo "  Web server stopped" || echo "  Web server was not running"
pkill -f "serveo.net" 2>/dev/null && echo "  Tunnel stopped" || echo "  Tunnel was not running"
echo "Done."
