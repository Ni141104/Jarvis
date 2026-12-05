#!/usr/bin/env bash
set -euo pipefail

# Lean Cloud Kairos entrypoint for 512 MB free-tier containers (e.g. Render).
# Running LiveKit's neural VAD/TurnDetector models in the same 512 MB container
# causes OOM kills, so RUN_VOICE_WORKER_IN_WEB defaults to "false".
export JARVIS_EXECUTION_MODE="${JARVIS_EXECUTION_MODE:-cloud}"
PORT="${PORT:-8000}"

if [[ "${RUN_VOICE_WORKER_IN_WEB:-false}" == "true" ]]; then
  if [[ -n "${LIVEKIT_URL:-}" && -n "${LIVEKIT_API_KEY:-}" && -n "${LIVEKIT_API_SECRET:-}" ]]; then
    echo "[Cloud Kairos] Starting LiveKit Voice Agent worker in background..."
    python -m jarvis.voice_agent start &
  fi
else
  echo "[Cloud Kairos] Lean web mode (RUN_VOICE_WORKER_IN_WEB=false) — keeping RAM under 512 MB."
fi

echo "[Cloud Kairos] Starting FastAPI + Nothing Intelligence UI on 0.0.0.0:${PORT}..."
exec uvicorn jarvis.presentation.main:app --host 0.0.0.0 --port "${PORT}" --workers 1
