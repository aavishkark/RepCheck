#!/usr/bin/env bash
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"

echo "Starting RepCheck backend on http://127.0.0.1:8000 ..."
(cd "$ROOT/backend" && ./.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000) &
BACK_PID=$!

echo "Starting RepCheck frontend on http://localhost:5173 ..."
(cd "$ROOT/frontend" && npm run dev) &
FRONT_PID=$!

trap "kill $BACK_PID $FRONT_PID 2>/dev/null || true" EXIT
wait
