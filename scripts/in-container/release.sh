#!/usr/bin/env bash
# Pack a release for install/opensol-install, after kbuild.sh and uboot-build.sh:
#   release.sh NAME [OUT]      NAME = kernel in /work/out, OUT = /work/out/release
set -euo pipefail
name=${1:?kernel out-name} out=${2:-/work/out/release}
k=/work/out/$name u=/work/out/uboot
d=$out/opensol-dc1-$name
rm -rf "$d" && mkdir -p "$d/files"
cp "$k/Image" "$k/dtbs/mt8781-daylight-dc1.dtb" "$k/release" "$d/"
cp "$k/config" "$d/kernel.config"
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
mkdir "$t/m" && zstd -q -dc "$k/modules.tar.zst" | tar -xC "$t/m"
find "$t/m" -type l -delete      # "build" points into the build container
tar -C "$t/m" --owner=0 --group=0 --sort=name -c lib | gzip -9n > "$d/modules.tar.gz"

# Boot slot payload: U-Boot, with the same kernel behind it as a last resort.
gzip -9nc "$k/Image" > "$t/Image.gz"
cp "$d/mt8781-daylight-dc1.dtb" "$t/dc1.dtb"
cp /opensol/uboot/payload.its "$t/"
(cd "$t" && /work/build/uboot/tools/mkimage -q -f payload.its payload.itb)
python3 -I - "$u/u-boot.bin" "$t/payload.itb" "$t/payload" <<'P'
import sys
sys.path.insert(0, "/opensol/scripts")
import bootimg
uboot, fit, out = sys.argv[1:]
open(out, "wb").write(bootimg.build_uboot_blob(open(uboot, "rb").read(), open(fit, "rb").read()))
P
gzip -9nc "$t/payload" > "$d/uboot-payload.gz"

cp /opensol/install/opensol-install "$d/"
cp /opensol/install/files/* /opensol/userspace/ucm2/conf.d/mt6789-dc1/* "$d/files/"
cp /opensol/docs/install.md "$d/README.md"
(cd "$d" && find . -type f ! -name SHA256SUMS | sed 's|^\./||' | sort | xargs sha256sum > SHA256SUMS)
tar -C "$out" --owner=0 --group=0 --sort=name -czf "$d.tar.gz" "$(basename "$d")"
(cd "$out" && sha256sum "$(basename "$d").tar.gz" | tee "$(basename "$d").tar.gz.sha256")
ls -l "$d"
