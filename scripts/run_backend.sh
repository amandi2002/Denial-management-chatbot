#!/usr/bin/env bash
# Start the backend bound to localhost only.
set -euo pipefail
cd "$(dirname "$0")/.."
exec .venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port "${API_PORT:-8000}" --no-access-log "$@"
