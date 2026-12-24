#!/usr/bin/env bash
# Rebuild the branch offered as denysvitali/dc-1-linux-kernel#7: a real merge
# of a mainline tag into the community `jagar` branch, with the recorded
# conflict resolutions, plus the MMSYS_ROUTE adaptation commit.
#   community-merge.sh [tag]        (default: MAINLINE_TAG from versions.env)
# Result: /work/pr branch jagar-<tag>. Needs history back to the merge base,
# hence a separate repo fetched with --shallow-since (not the depth-1 tag in
# /work/linux).
set -euo pipefail
. /opensol/scripts/versions.env
tag=${1:-$MAINLINE_TAG}
P=/opensol/patches/fwd-v7.4-rc2
[ -d /work/pr/.git ] || { git init -q /work/pr; git -C /work/pr remote add community "$COMMUNITY_URL"; git -C /work/pr remote add mainline "$MAINLINE_MIRROR"; }
cd /work/pr
git fetch -q --shallow-since=2026-06-15 community "$COMMUNITY_BRANCH"
git fetch -q --shallow-since=2026-06-15 mainline "refs/tags/$tag:refs/tags/$tag"
git checkout -q -f -B "jagar-$tag" "community/$COMMUNITY_BRANCH"
git -c user.name=x -c user.email=x@x merge --no-ff --no-commit "$tag" >/dev/null 2>&1 || true
python3 -I "$P/resolve.py" --swap
git -c user.name="${GIT_AUTHOR_NAME:-Alex Pawlowski}" -c user.email="${GIT_AUTHOR_EMAIL:-1180980+pawlowskialex@users.noreply.github.com}" commit -q -F "$P/merge-msg.txt"
python3 -I "$P/fix-mmsys-route.py" drivers/soc/mediatek/mt6789-mmsys.h
git -c user.name="${GIT_AUTHOR_NAME:-Alex Pawlowski}" -c user.email="${GIT_AUTHOR_EMAIL:-1180980+pawlowskialex@users.noreply.github.com}" commit -q -am "soc: mediatek: mt6789: adapt routes to the v7.4 MMSYS_ROUTE()

v7.4 split MMSYS_ROUTE(from, to, ...) into MMSYS_ROUTE(from, fsid, to,
tsid, ...), so that a component type and its instance number are passed
separately. Convert the 21 MT6789 routes. The expanded DDP_COMPONENT_*
identifiers are unchanged."
git log --oneline -3
echo "tree: $(git rev-parse HEAD^{tree})  (PR #7 for v7.4-rc2: 0da185ccef2a870666fb347bbabbe304095113de)"
