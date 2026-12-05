#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../backend"

PYTHON_BIN="python3.12"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  PYTHON_BIN="python3"
fi

"$PYTHON_BIN" -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"
python -m jarvis.voice_agent download-files

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created backend/.env — add your LiveKit and Telegram/ntfy credentials before running."
fi

echo "Setup complete. Run ./scripts/run_voice_mac.sh to talk to JARVIS on your Mac."
