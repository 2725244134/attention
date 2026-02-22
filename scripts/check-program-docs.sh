#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${MONOREPO_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
REPO_DIR="${COMMIT_REPO_DIR:-$(pwd)}"

PROGRAMS_DIR=""
for candidate in \
  "$ROOT_DIR/orchestrator/PROGRAMS"
do
  if [[ -d "$candidate" ]]; then
    PROGRAMS_DIR="$candidate"
    break
  fi
done

if [[ -z "$PROGRAMS_DIR" ]]; then
  echo "[program-hook] skip: orchestrator/PROGRAMS not found under $ROOT_DIR"
  exit 0
fi

# Do not block initial commit in a repo without HEAD.
if git -C "$REPO_DIR" rev-parse --verify HEAD >/dev/null 2>&1; then
  last_commit_ts="$(git -C "$REPO_DIR" log -1 --format=%ct)"
else
  exit 0
fi

latest_program_ts="$(
  find "$PROGRAMS_DIR" -type f \
    ! -path '*/_TEMPLATE/*' \
    -exec stat -c '%Y' {} + 2>/dev/null | sort -nr | head -n1
)"

if [[ -z "$latest_program_ts" ]]; then
  echo "[program-hook] block: no program docs found under $PROGRAMS_DIR"
  echo "Please update Program docs before commit."
  exit 1
fi

if (( latest_program_ts <= last_commit_ts )); then
  echo "[program-hook] block: Program docs are not updated for this commit."
  echo ""
  echo "Required updates under $PROGRAMS_DIR, for example:"
  echo "  - STATUS.yml"
  echo "  - PROGRAM.md"
  echo "  - workspace/HANDOFF.md or workspace/RESULT.md"
  echo ""
  echo "Then retry: git commit"
  exit 1
fi

exit 0
