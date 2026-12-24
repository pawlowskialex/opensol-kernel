#!/usr/bin/env bash
# Fetch the pinned sources into the volume:
#   /work/linux    mainline at MAINLINE_TAG (shallow)
#   /work/u-boot   U-Boot at uboot/BASE (shallow)
#   workspace.sh --generators   also what patches/make-*.py need
#                               (see docs/building.md "Changing a patch")
set -euo pipefail
. /opensol/scripts/versions.env
mkdir -p /work/linux /work/u-boot

cd /work/linux
[ -d .git ] || git init -q
git remote get-url mainline >/dev/null 2>&1 || git remote add mainline "$MAINLINE_MIRROR"
echo ">> Linux $MAINLINE_TAG"
git rev-parse -q --verify "$MAINLINE_TAG^{commit}" >/dev/null ||
    git fetch -q --depth=1 mainline "refs/tags/$MAINLINE_TAG:refs/tags/$MAINLINE_TAG"

cd /work/u-boot
[ -d .git ] || git init -q
git remote get-url origin >/dev/null 2>&1 || git remote add origin https://github.com/u-boot/u-boot.git
base=$(cat /opensol/uboot/BASE)
echo ">> U-Boot $base"
git rev-parse -q --verify "$base^{commit}" >/dev/null ||
    git fetch -q --depth=1 origin "refs/tags/$base:refs/tags/$base"

[ "${1:-}" = --generators ] || exit 0

# The dc-1-pmos kernel carried to MAINLINE_TAG: source of some data tables.
cd /work/linux
echo ">> $PORT_BRANCH"
git fetch -q --depth=1 "$PORT_URL" "+$PORT_BRANCH:fwd/$MAINLINE_TAG"
# These series are taken from their patches; the others are generated.
wt=/work/wt/dts
[ -d "$wt" ] || git worktree add -q --detach "$wt" "$MAINLINE_TAG"
cd "$wt"
for s in 01-mt6789-bindings 02-mt6789-clk 03-mt6789-pinctrl 05-mt6789-dts; do
    git checkout -q -f --detach "$MAINLINE_TAG"
    if [ "$s" = 02-mt6789-clk ]; then ls /opensol/patches/$s/v*-0*.patch; else ls /opensol/patches/$s/0*.patch; fi |
        grep -v cover-letter | xargs git am -q --committer-date-is-author-date
    git branch -f "opensol/$s"
    echo "opensol/$s: $(git rev-list --count "$MAINLINE_TAG"..HEAD) commits"
done
