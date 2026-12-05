#!/usr/bin/env bash
set -euo pipefail

# Single-container Cloud Kairos entrypoint (runs FastAPI + Nothing Intelligence UI + LiveKit voice worker)
export JARVIS_EXECUTION_MODE="${JARVIS_EXECUTION_MODE:-cloud}"
PORT="${PORT:-8000}"

if [[ -n "${LIVEKIT_URL:-}" && -n "${LIVEKIT_API_KEY:-}" && -n "${LIVEKIT_API_SECRET:-}" ]]; then
  echo "[Cloud Kairos] Starting LiveKit Voice Agent worker in background..."
  python -m jarvis.voice_agent start &
else
  echo "[Cloud Kairos] LiveKit credentials not set; starting API + Nothing Intelligence UI only."
fi

echo "[Cloud Kairos] Starting FastAPI + Nothing Intelligence UI on 0.0.0.0:${PORT}..."
exec uvicorn jarvis.presentation.main:app --host 0.0.0.0 --port "${PORT}"
