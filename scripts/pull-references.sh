#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REFERENCES_DIR="$ROOT_DIR/references"
REMOTE="origin"
BRANCH="main"

usage() {
  cat <<'EOF'
Usage:
  ./scripts/pull-references.sh [options] [repo_name ...]

Options:
  -r, --remote <name>    Remote name (default: origin)
  -b, --branch <name>    Branch name (default: main)
  -h, --help             Show help

Examples:
  ./scripts/pull-references.sh
  ./scripts/pull-references.sh bub republic
  ./scripts/pull-references.sh --branch dev bub
EOF
}

declare -a TARGET_REPOS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    -r|--remote)
      REMOTE="${2:-}"
      shift 2
      ;;
    -b|--branch)
      BRANCH="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      echo "Unknown option: $1" >&2
      usage
      exit 1
      ;;
    *)
      TARGET_REPOS+=("$1")
      shift
      ;;
  esac
done

if [[ -z "$REMOTE" || -z "$BRANCH" ]]; then
  echo "Remote and branch must be non-empty." >&2
  exit 1
fi

if [[ ! -d "$REFERENCES_DIR" ]]; then
  echo "References directory not found: $REFERENCES_DIR" >&2
  exit 1
fi

if [[ ${#TARGET_REPOS[@]} -eq 0 ]]; then
  while IFS= read -r repo_path; do
    TARGET_REPOS+=("$(basename "$repo_path")")
  done < <(
    find "$REFERENCES_DIR" -mindepth 1 -maxdepth 1 -type d | sort
  )
fi

if [[ ${#TARGET_REPOS[@]} -eq 0 ]]; then
  echo "No reference repositories found under: $REFERENCES_DIR"
  exit 0
fi

ok_count=0
skip_count=0
fail_count=0

for repo_name in "${TARGET_REPOS[@]}"; do
  repo_dir="$REFERENCES_DIR/$repo_name"
  echo "==> $repo_name"

  if [[ ! -d "$repo_dir" ]]; then
    echo "  [skip] missing directory: $repo_dir"
    ((skip_count+=1))
    continue
  fi

  if [[ ! -e "$repo_dir/.git" ]]; then
    echo "  [skip] not a git repository: $repo_dir"
    ((skip_count+=1))
    continue
  fi

  if [[ -n "$(git -C "$repo_dir" status --porcelain)" ]]; then
    echo "  [skip] working tree is dirty"
    ((skip_count+=1))
    continue
  fi

  if ! git -C "$repo_dir" remote get-url "$REMOTE" >/dev/null 2>&1; then
    echo "  [skip] remote not found: $REMOTE"
    ((skip_count+=1))
    continue
  fi

  if ! git -C "$repo_dir" show-ref --verify --quiet "refs/remotes/$REMOTE/$BRANCH"; then
    git -C "$repo_dir" fetch "$REMOTE" --prune >/dev/null 2>&1 || true
  fi

  if ! git -C "$repo_dir" show-ref --verify --quiet "refs/remotes/$REMOTE/$BRANCH"; then
    echo "  [skip] remote branch not found: $REMOTE/$BRANCH"
    ((skip_count+=1))
    continue
  fi

  if git -C "$repo_dir" pull --ff-only "$REMOTE" "$BRANCH"; then
    echo "  [ok] updated"
    ((ok_count+=1))
  else
    echo "  [fail] pull failed"
    ((fail_count+=1))
  fi
done

echo
echo "Summary: ok=$ok_count skip=$skip_count fail=$fail_count"

if [[ $fail_count -gt 0 ]]; then
  exit 1
fi

