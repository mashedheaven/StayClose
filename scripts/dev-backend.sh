#!/usr/bin/env bash
# Run the API with auto-reload. Reads backend/.env (copy it from backend/.env.example).
set -euo pipefail
cd "$(dirname "$0")/../backend"
if [ ! -x .venv/bin/uvicorn ]; then
  echo "Set up the backend first: python3 -m venv backend/.venv && backend/.venv/bin/pip install -e 'backend[dev]'" >&2
  exit 1
fi
.venv/bin/stayclose migrate
exec .venv/bin/uvicorn stayclose.main:app --reload --port "${PORT:-8000}"
