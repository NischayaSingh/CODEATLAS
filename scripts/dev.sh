#!/bin/bash
set -eu
.venv/bin/uvicorn codeatlas.api:app --port 8000 &
backend=$!
(cd frontend && exec npm run dev -- --strictPort) &
frontend=$!
trap 'kill "$backend" "$frontend" 2>/dev/null || true' EXIT
trap 'exit 0' INT TERM
while kill -0 "$backend" && kill -0 "$frontend"; do sleep 1; done
exit 1
