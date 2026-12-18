#!/usr/bin/env bash
# One-time local setup for Linux/macOS. Run from the project root: ./scripts/setup.sh
# Does NOT download Ollama models (run: ollama pull qwen3.5:4b && ollama pull bge-m3).
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
(cd frontend && npm install --no-fund --no-audit)
.venv/bin/python scripts/seed_demo.py
.venv/bin/python scripts/check_environment.py
echo "Start everything with: .venv/bin/python scripts/dev.py"
