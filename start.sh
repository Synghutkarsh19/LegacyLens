#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Starting LegacyLens AI Backend on http://127.0.0.1:8000 ..."
(
  cd "$ROOT_DIR/backend"
  exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
) &
BACKEND_PID=$!

echo "Starting LegacyLens AI Frontend on http://localhost:3000 ..."
(
  cd "$ROOT_DIR/frontend"
  exec npm run dev
) &
FRONTEND_PID=$!

cleanup() {
  kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Waiting for LegacyLens AI web UI to become ready..."
for _ in $(seq 1 40); do
  if curl -s -o /dev/null http://localhost:3000 && curl -s -o /dev/null http://127.0.0.1:8000/api/health; then
    echo "LegacyLens AI is live at http://localhost:3000"
    if command -v open >/dev/null 2>&1; then
      open "http://localhost:3000"
    fi
    break
  fi
  sleep 0.5
done

wait
