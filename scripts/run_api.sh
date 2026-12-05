#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../backend"
source .venv/bin/activate
exec uvicorn jarvis.presentation.main:app --host 0.0.0.0 --port 8000 --reload
