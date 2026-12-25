#!/usr/bin/env bash
# Check that patches/[0-9]*/*.patch are exactly the commits of
# opensol/m2-integration (by patch-id), after an export:
#   docker run --rm -v opensol-work:/work:ro -v "$PWD:/opensol:ro" opensol-env:latest \
#       bash /opensol/scripts/in-container/check-export-sync.sh
set -euo pipefail
. /opensol/scripts/versions.env
cd /work/linux
for f in /opensol/patches/[0-9]*/*.patch; do
    echo "$(git patch-id --stable < "$f" | cut -d' ' -f1) ${f#/opensol/patches/}"
done | sort > /tmp/exp.txt
git log --format=%H $MAINLINE_TAG..opensol/m2-integration | while read -r c; do
    git show --format= "$c" | git patch-id --stable | sed "s/ .*/ $c/"
done | sort > /tmp/int.txt
echo "integration $(wc -l < /tmp/int.txt), exported $(wc -l < /tmp/exp.txt)"
echo "== exported, not in the integration:"
join -v1 /tmp/exp.txt /tmp/int.txt | cut -d' ' -f2
echo "== in the integration, not exported:"
join -v2 /tmp/exp.txt /tmp/int.txt | while read -r _ c; do git log -1 --format='%h %s' "$c"; done
