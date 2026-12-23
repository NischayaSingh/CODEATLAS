#!/bin/bash
set -eu
CODEATLAS_ENABLE_WORKSPACE=1 .venv/bin/python -m uvicorn codeatlas.api:app --reload --reload-dir backend --timeout-graceful-shutdown 3 --port "${CODEATLAS_PORT:-8000}" &
backend=$!
(cd frontend && exec npm run dev -- --strictPort --port "${VITE_PORT:-5173}") &
frontend=$!
trap 'kill "$backend" "$frontend" 2>/dev/null || true' EXIT
trap 'exit 0' INT TERM
while kill -0 "$backend" && kill -0 "$frontend"; do sleep 1; done
exit 1
