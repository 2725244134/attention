#!/usr/bin/env bash

set -euo pipefail

cd /workspace

if [[ "${KIMI_RUN_ONCE:-0}" == "1" ]]; then
  exec python /workspace/telegram/poll_telegram.py --once
fi

interval="${KIMI_POLL_INTERVAL:-3}"

while true; do
  python /workspace/telegram/poll_telegram.py --once
  sleep "${interval}"
done
