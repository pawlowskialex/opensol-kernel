#!/usr/bin/env bash
# Smoke-test the DC-1 U-Boot on QEMU's virt machine (no device needed).
#
#   uboot/qemu-smoke.sh [MAX_SECONDS]
#
# QEMU stands in for LK: it loads the kernel-slot blob at the start of RAM
# (0x40000000, as LK does) and enters it with x0 = a devicetree carrying
# /memory, /chosen/bootargs and the initrd range. Like LK, the ramdisk goes to
# 0x66f00000 and the devicetree right behind the image (QEMU's own choice of
# 0x48000000+ would land in the DC-1's reserved memory). The payload FIT holds a
# 4 KiB "kernel" that only spins, so once U-Boot has handed over, x0 is the
# devicetree Linux would get. Checks:
#   - the CPU spins in the test kernel (U-Boot relocated, found the FIT,
#     ran bootm). The script waits up to MAX_SECONDS (default 60) for that:
#     in QEMU the PMIC keys can't be read, "button" then reports success
#     (cmd/button.c returns !state, also for an error), so the boot menu
#     opens and boots its default entry after 30 s;
#   - the handed-over devicetree: bootargs (LK's without swiotlb=noforce, plus
#     bootargs_extra), initrd range, memory, u-boot,version, framebuffer;
#   - a picture of U-Boot's console (the framebuffer from the control DT;
#     QEMU has no display overlay, so the DT's buffer 0 is used).
# Output: out/uboot-qemu/{handover.dts,console.png,registers.txt}.
set -euo pipefail
cd "$(dirname "$0")/.."
secs=${1:-60}
out=out/uboot-qemu; rm -rf $out; mkdir -p $out
work=/work/out/uboot/qemu

docker run --rm -v opensol-work:/work -v "$PWD:/opensol:ro" opensol-env:latest bash -c "
    set -e; mkdir -p $work; cd $work
    python3 -I - <<'PY'
import struct
img = bytearray(4096)
struct.pack_into('<I', img, 0, 0x14000010)            # b 0x40
struct.pack_into('<QQQ', img, 8, 0, len(img), 0xa)    # text_offset, image_size, flags
img[56:60] = b'ARM\x64'
struct.pack_into('<I', img, 0x40, 0x14000000)         # b .
open('Image', 'wb').write(img)
PY
    gzip -9 -n -c Image > Image.gz
    cp ${KERNEL_OUT:-/work/out/opensol120}/dtbs/mt8781-daylight-dc1.dtb dc1.dtb
    cp /opensol/uboot/payload.its . && /work/build/uboot/tools/mkimage -q -f payload.its payload.itb
    python3 -I -c '
import sys; sys.path.insert(0, \"/opensol/scripts\"); import bootimg
open(\"blob.bin\", \"wb\").write(bootimg.build_uboot_blob(open(\"/work/out/uboot/u-boot.bin\", \"rb\").read(), open(\"payload.itb\", \"rb\").read()))'
    head -c 3000000 /dev/urandom > initrd
    tar -C $work -cf - blob.bin initrd
" | tar -C $out -xf -

sock=$out/mon.sock
qemu() { nix shell nixpkgs#qemu nixpkgs#dtc -c "$@"; }
# virtualization=on: with EL2 present QEMU answers SMCs itself (PSCI; other
# SiP calls such as the UFS one get NOT_SUPPORTED instead of an undefined
# instruction). U-Boot then runs at EL2; on the DC-1 it runs at EL1.
machine=(-machine virt,gic-version=3,virtualization=on -cpu cortex-a76 -m 8G -smp 1)
qemu qemu-system-aarch64 "${machine[@]}" -machine dumpdtb=$out/lk.dtb -display none >/dev/null 2>&1
isz=$(stat -c %s $out/initrd)
qemu sh -c "fdtput -t s $out/lk.dtb /chosen bootargs 'console=tty0 swiotlb=noforce root=/dev/ram bootconfig' &&
    fdtput -t x $out/lk.dtb /chosen linux,initrd-start 0x66f00000 &&
    fdtput -t x $out/lk.dtb /chosen linux,initrd-end $(printf '%x' $((0x66f00000 + isz)))"
qemu qemu-system-aarch64 "${machine[@]}" -kernel $out/blob.bin -dtb $out/lk.dtb \
    -device loader,file=$out/initrd,addr=0x66f00000,force-raw=on \
    -display none -serial null -monitor unix:$sock,server,nowait -pidfile $out/qemu.pid &
trap 'kill "$(cat $out/qemu.pid 2>/dev/null)" 2>/dev/null || true' EXIT
mon() { printf '%s\n' "$1" | nc -U -w 2 $sock >/dev/null; }
for ((t = 0; t < secs; t += 2)); do
    sleep 2
    printf 'info registers\n' | nc -U -w 2 $sock | tr -d '\r' > $out/registers.txt || true
    x0=$(sed -n 's/.*X00=\([0-9a-f]*\).*/\1/p' $out/registers.txt | head -1)
    pc=$(sed -n 's/.*PC=\([0-9a-f]*\).*/\1/p' $out/registers.txt | head -1)
    [ "$pc" = 0000000044000040 ] && break
done
# The monitor drops a command that arrives while the previous client is closing.
save() { # ADDRESS SIZE FILE
    for _ in 1 2 3 4 5; do
        mon "pmemsave $1 $2 \"$PWD/$3\"" || true
        sleep 1
        [ "$(stat -c %s "$3" 2>/dev/null)" = $(($2)) ] && return
    done
    echo "could not read guest memory at $1" >&2; exit 1
}
save "0x$x0" 0x40000 $out/handover.dtb
save 0xfe8c1000 $((4864 * 1600)) $out/fb.raw
kill "$(cat $out/qemu.pid)"

echo "pc=0x$pc x0=0x$x0 (test kernel spins at 0x44000040)"
nix shell nixpkgs#dtc -c dtc -q -I dtb -O dts $out/handover.dtb -o $out/handover.dts 2>/dev/null || true
uv run -q --with pillow python3 -I - "$out" <<'PY'
import sys
from PIL import Image
out = sys.argv[1]
raw = open(f"{out}/fb.raw", "rb").read()
im = Image.frombuffer("RGBX", (1200, 1600), raw, "raw", "BGRX", 4864, 1)
im.convert("L").resize((600, 800)).save(f"{out}/console.png")
PY
[ -n "${KEEP:-}" ] || rm -f $out/fb.raw $out/initrd $out/blob.bin $out/lk.dtb $sock
grep -E 'bootargs|initrd|u-boot,version|reg = <0x00 0x40000000|framebuffer@|stride' $out/handover.dts || true
# U-Boot's console log (fdt_bootlog), from the handed-over tree
nix shell nixpkgs#dtc -c fdtget -t s $out/handover.dtb /chosen opensol,u-boot-log > $out/u-boot.log 2>/dev/null &&
    echo "u-boot.log: $(wc -l < $out/u-boot.log) lines"
