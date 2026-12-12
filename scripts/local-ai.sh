#!/usr/bin/env bash
set -eu
server=${LLAMA_SERVER:-.local-ai/ollama/llama-server}
weights=${GGUF_MODEL:-.local-ai/qwen.gguf}
port=${CODEATLAS_AI_PORT:-11447}
export CODEATLAS_MODEL=openai/qwen3 CODEATLAS_TOOL_LIMIT=1
export CODEATLAS_API_BASE="http://127.0.0.1:$port/v1"
export LITELLM_LOCAL_MODEL_COST_MAP=True CODEATLAS_MODEL_TIMEOUT=90
# Local endpoint only. Avoid sending any inherited cloud credential.
export OPENAI_API_KEY=local
if ! test -x "$server" || ! test -r "$weights"; then
  echo 'Set LLAMA_SERVER and GGUF_MODEL to the llama-server executable and model file.' >&2
  exit 1
fi
"$server" --host 127.0.0.1 --port "$port" -m "$weights" -ngl 0 --device none --no-warmup &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
trap 'exit 0' INT TERM
for i in {1..120}; do
  kill -0 "$pid" || exit 1
  if curl -fs "http://127.0.0.1:$port/health" >/dev/null; then
    if [ "${1:-}" = verify ]; then
      .venv/bin/python scripts/verify_live_ai.py
    else
      bash scripts/dev.sh
    fi
    exit 0
  fi
  sleep 1
done
echo "Local model startup timed out" >&2
exit 1
