#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND_DIR="$ROOT/backend"
FRONTEND_DIR="$ROOT/frontend"
VENV_DIR="$BACKEND_DIR/.venv"
VENV_PY="$VENV_DIR/bin/python"

# 1. Verify Node.js (18+) & npm
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "ERROR: Node.js (18+) and npm are required for the frontend." >&2
  echo "Install from https://nodejs.org/ and re-run ./start.sh." >&2
  exit 1
fi
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
if [ "$NODE_MAJOR" -lt 18 ]; then
  echo "ERROR: Node.js v$(node -v) detected, but RepCheck requires Node.js 18+." >&2
  exit 1
fi

# 2. Warn (do not block) if .env is missing
if [ ! -f "$ROOT/.env" ]; then
  echo "NOTE: No .env file found at repo root."
  echo "      RepCheck will run in deterministic fallback mode."
  echo "      For Groq LLM assessment: cp .env.example .env and add GROQ_API_KEY."
fi

# 3. Create backend/.venv if missing (requires Python 3.11+)
if [ ! -x "$VENV_PY" ]; then
  PY_BIN=""
  for cand in python3.13 python3.12 python3.11 python3; do
    if command -v "$cand" >/dev/null 2>&1; then
      if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >/dev/null 2>&1; then
        PY_BIN="$cand"
        break
      fi
    fi
  done
  if [ -z "$PY_BIN" ]; then
    echo "ERROR: Python 3.11+ was not found. Install Python 3.11+ and re-run ./start.sh." >&2
    exit 1
  fi
  echo "Creating Python virtual environment in backend/.venv using $PY_BIN ..."
  "$PY_BIN" -m venv "$VENV_DIR"
fi

# 4. Install backend dependencies if core imports (including OpenCV CSRT) are missing
if ! "$VENV_PY" -c "import fastapi, uvicorn, multipart, dotenv, pydantic, openai, numpy, cv2, mediapipe; assert hasattr(cv2, 'TrackerCSRT_create') or hasattr(getattr(cv2, 'legacy', None), 'TrackerCSRT_create')" >/dev/null 2>&1; then
  echo "Installing backend Python dependencies (first run may take 1-2 minutes)..."
  "$VENV_PY" -m pip install --upgrade pip
  "$VENV_PY" -m pip install -r "$BACKEND_DIR/requirements.txt"
fi

# 5. Install frontend dependencies if Vite is missing
if [ ! -x "$FRONTEND_DIR/node_modules/.bin/vite" ]; then
  echo "Installing frontend dependencies in frontend/ ..."
  (cd "$FRONTEND_DIR" && npm install)
fi

echo "Starting RepCheck backend on http://127.0.0.1:8000 ..."
(cd "$BACKEND_DIR" && "$VENV_PY" -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload) &
BACK_PID=$!

echo "Starting RepCheck frontend on http://localhost:5173 ..."
(cd "$FRONTEND_DIR" && npm run dev) &
FRONT_PID=$!

echo "RepCheck launched! Open http://localhost:5173 in your browser."

trap 'kill "$BACK_PID" "$FRONT_PID" 2>/dev/null || true' EXIT
wait
