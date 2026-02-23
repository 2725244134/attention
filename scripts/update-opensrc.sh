#!/bin/bash
# Update all opensrc repos

cd "$(dirname "$0")/opensrc/repos" || exit 1

for repo in */; do
    repo="${repo%/}"
    if [ -d "$repo/.git" ]; then
        echo "Updating $repo..."
        cd "$repo" && git pull --ff-only && cd - > /dev/null
    fi
done
