#!/usr/bin/env bash

set -euo pipefail

if [[ -f "/workspace/kimi-reqs.txt" ]]; then
  echo "Installing additional requirements from /workspace/kimi-reqs.txt"
  uv pip install -r /workspace/kimi-reqs.txt -p /app/.venv/bin/python
fi

if [[ -f "/workspace/startup.sh" ]]; then
  exec bash /workspace/startup.sh
fi

echo "Missing required startup script: /workspace/startup.sh" >&2
exit 1
