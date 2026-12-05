#!/usr/bin/env bash
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/../backend"
source .venv/bin/activate
exec python -m jarvis.voice_agent dev
