#!/usr/bin/env bash
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}/backend"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "Virtual environment not found. Run ./scripts/setup_mac.sh first."
  exit 1
fi

echo "Starting Kairos Mac Edge Worker (outbound Supabase Realtime relay)..."
exec .venv/bin/python -m jarvis.mac_relay_worker
