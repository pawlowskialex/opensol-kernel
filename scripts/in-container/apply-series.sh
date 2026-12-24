#!/usr/bin/env bash
# Build the opensol kernel branch from the exported patches (patches/series)
# on top of MAINLINE_TAG. No generators and no other branches needed.
#   apply-series.sh [BRANCH]      (default: opensol/v7.4)
# Dates and committer are fixed, so everyone gets the same commit IDs.
set -euo pipefail
. /opensol/scripts/versions.env
branch=${1:-opensol/v7.4}
wt=/work/wt/series
cd /work/linux
if [ -d "$wt" ]; then git worktree remove --force "$wt"; fi
git worktree prune
git worktree add -q --detach "$wt" "$MAINLINE_TAG"
cd "$wt"
noreply=1180980+pawlowskialex@users.noreply.github.com
export GIT_COMMITTER_NAME="Alex Pawlowski" GIT_COMMITTER_EMAIL=$noreply
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
n=1000
while read -r p; do
    n=$((n + 1))
    sed "1,/^\$/s/^From: Alex Pawlowski <.*>/From: Alex Pawlowski <$noreply>/" "/opensol/patches/$p" > "$t/$n.patch"
done < /opensol/patches/series
git am -q --committer-date-is-author-date "$t"/*.patch
git branch -f "$branch"
echo "$branch: $(git rev-list --count "$MAINLINE_TAG"..HEAD) commits, HEAD $(git rev-parse HEAD), tree $(git rev-parse 'HEAD^{tree}')"
