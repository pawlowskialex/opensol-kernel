#!/usr/bin/env bash
# DEVELOPMENT ONLY: build the decoder module from the current series 23
# generator as mtk-vcodec-decN (scripts/in-container/vdec-mod.sh) and swap it
# in on the running tablet kernel, without a reboot:
#   scripts/tools/vdec/vdec-swap.sh N [BUILD]
# N must be new for every load since the last boot (no module unloading).
# The decoder node is unbound from whichever mtk-vcodec-dec* driver has it,
# then the new module binds it. A reboot returns to the installed module.
set -eo pipefail
here="$(cd "$(dirname "$0")/../../.." && pwd)"
n=$1; build=${2:-opensol113}
dc1() { "$here/scripts/dc1" "$@"; }
docker run --rm -v opensol-work:/work -v "$here:/opensol:ro" opensol-env:latest \
    bash /opensol/scripts/in-container/vdec-mod.sh "$n" "$build" 2>&1 |
    grep -v 'compiler differs\|built by\|You are using' |
    grep -A4 'warning:\|error:\|anchor\|Error\|vermagic\|SMP\|\.ko$'
cid=$(docker create -v opensol-work:/work opensol-env:latest true)
trap 'docker rm -f "$cid" >/dev/null' EXIT
mkdir -p "$here/out/vdec/mod"
docker cp -q "$cid:/work/mod/vc$n/mtk-vcodec-dec$n.ko" "$here/out/vdec/mod/"
dc1 "cat > /var/tmp/vdec/mtk-vcodec-dec$n.ko" < "$here/out/vdec/mod/mtk-vcodec-dec$n.ko"
dc1 "set -e
dev=16025000.video-codec
cur=\$(basename \"\$(readlink /sys/bus/platform/devices/\$dev/driver 2>/dev/null)\" 2>/dev/null || true)
[ -n \"\$cur\" ] && [ \"\$cur\" != . ] && echo \$dev | sudo tee /sys/bus/platform/drivers/\$cur/unbind >/dev/null
sudo insmod /var/tmp/vdec/mtk-vcodec-dec$n.ko
sleep 0.5
echo bound to: \$(basename \"\$(readlink /sys/bus/platform/devices/\$dev/driver)\")
for v in /sys/class/video4linux/video*; do echo \$v: \$(cat \$v/name); done"
