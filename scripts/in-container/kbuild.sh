#!/usr/bin/env bash
# Build a kernel for on-device testing.
#   kbuild.sh <git-ref> <base-config-path> <localversion> <name>
# Output: /work/out/<name>/{Image,dtbs/,modules.tar.zst,config,release}
set -euo pipefail
ref=$1 cfg=$2 lv=$3 name=$4
src=/work/linux O=/work/build/$name out=/work/out/$name
cd "$src"
git checkout -q -f --detach "$ref"
mkdir -p "$O" "$out"
cp "$cfg" "$O/.config"
./scripts/config --file "$O/.config" --set-str LOCALVERSION "$lv" --disable LOCALVERSION_AUTO
mk() { make -s O="$O" ARCH=arm64 LLVM=1 -j"${JOBS:-8}" "$@"; }
mk olddefconfig
mk Image modules dtbs
rel=$(mk -s kernelrelease)
rm -rf "$out"/*
cp "$O/arch/arm64/boot/Image" "$out/"
cp "$O/.config" "$out/config"
echo "$rel" > "$out/release"
mkdir -p "$out/dtbs" && cp "$O"/arch/arm64/boot/dts/mediatek/mt*.dtb "$out/dtbs/" 2>/dev/null || true
staging=$(mktemp -d)
mk modules_install INSTALL_MOD_PATH="$staging" INSTALL_MOD_STRIP=1 >/dev/null
tar -C "$staging" -c lib | zstd -q -19 -T0 -o "$out/modules.tar.zst"
rm -rf "$staging"
echo "built $rel from $(git rev-parse --short HEAD): $(du -h "$out/Image" | cut -f1) Image, $(du -h "$out/modules.tar.zst" | cut -f1) modules"
