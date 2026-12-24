#!/usr/bin/env bash
# Decode out/vdec/<name>.h264 on the tablet with vdec.py and compare with
# out/vdec/<name>.yuv (ffmpeg). Prints one line per frame (display order).
#   scripts/tools/vdec/run-test.sh <name> [frames] [VAR=value ...]
set -euo pipefail
here="$(cd "$(dirname "$0")/../../.." && pwd)"
name=$1; n=${2:-8}; shift $(( $# >= 2 ? 2 : 1 )); envs="$*"
dc1() { "$here/scripts/dc1" "$@"; }
dc1 'cat > /var/tmp/vdec/vdec.py' < "$here/scripts/tools/vdec/vdec.py"
dc1 "cat > /var/tmp/vdec/$name.h264" < "$here/out/vdec/$name.h264"
dc1 "cd /var/tmp/vdec && sudo $envs python3 vdec.py h264 $name.h264 $name.bin $n" > "$here/out/vdec/$name.log" 2>&1 ||
    { tail -5 "$here/out/vdec/$name.log"; exit 1; }
dc1 "sudo cat /var/tmp/vdec/$name.bin" > "$here/out/vdec/$name.bin"
dc1 "sudo cat /var/tmp/vdec/$name.bin.json" > "$here/out/vdec/$name.bin.json"
python3 "$here/scripts/tools/vdec/mm21.py" "$here/out/vdec/$name.bin" "$here/out/vdec/$name.yuv" \
    "$here/out/vdec/$name.out.yuv" | grep '^frame' |
    awk -v n="$name" 'BEGIN{printf "%s:", n} {printf "  %s%s %s/%s", $2, $5, $9, $12} END {print ""}'
