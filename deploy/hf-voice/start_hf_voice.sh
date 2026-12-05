#!/usr/bin/env bash
set -euo pipefail

export JARVIS_EXECUTION_MODE="${JARVIS_EXECUTION_MODE:-cloud}"
PORT="${PORT:-7860}"

# Tiny HTTP health server on port 7860 so Hugging Face Spaces marks the container Running
python -c "
import http.server, socketserver, threading

class HealthHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{\"status\":\"ok\",\"service\":\"kairos-hf-voice-worker\"}')
    def log_message(self, format, *args):
        pass

with socketserver.TCPServer(('0.0.0.0', ${PORT}), HealthHandler) as httpd:
    httpd.serve_forever()
" &

echo "[Kairos HF Voice] Starting LiveKit Voice Agent worker (16GB RAM Space)..."
exec python -m jarvis.voice_agent start
