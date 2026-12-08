#!/usr/bin/env bash
# Run the reminder scheduler loop (plan -> dispatch -> housekeeping every N seconds).
set -euo pipefail
cd "$(dirname "$0")/../backend"
exec .venv/bin/stayclose worker --interval "${INTERVAL:-30}"
