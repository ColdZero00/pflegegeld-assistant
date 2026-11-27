#!/usr/bin/env bash
# macOS/Linux: starts backend and frontend. Run from the repo root: ./scripts/dev.sh
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt; }
.venv/bin/uvicorn app.main:app --reload --port 8000 &
cd "$ROOT/frontend"
[ -d node_modules ] || npm install
npm run dev
