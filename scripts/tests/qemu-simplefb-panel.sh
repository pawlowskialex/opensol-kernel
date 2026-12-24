#!/usr/bin/env bash
# Boot a kernel in QEMU virt with a simple-framebuffer whose "panel" phandle
# carries rotation/width-mm/height-mm, like the DC-1 DT since opensol17.
# Exercises simpledrm + fbcon (incl. rotation) without the tablet.
#   qemu-simplefb-panel.sh <Image> [rotation]   (run in the opensol-qemu image)
# The kernel needs PL011 (CONFIG_SERIAL_AMBA_PL011_CONSOLE). It ends in a
# "no root" panic; anything before that is what we are after.
set -euo pipefail
img=$1 rot=${2:-180} d=$(mktemp -d)
qemu-system-aarch64 -M virt,dumpdtb=$d/virt.dtb -cpu cortex-a76 -m 2048 -nographic >/dev/null
dtc -q -I dtb -O dts $d/virt.dtb > $d/q.dts
cat >> $d/q.dts <<DTS
/ {
	panel: panel {
		status = "disabled";
		rotation = <$rot>;
		width-mm = <160>;
		height-mm = <213>;
	};
	reserved-memory {
		#address-cells = <2>;
		#size-cells = <2>;
		ranges;
		fb@be000000 {
			reg = <0 0xbe000000 0 0x800000>;
			no-map;
		};
	};
	chosen {
		#address-cells = <2>;
		#size-cells = <2>;
		ranges;
		framebuffer@be000000 {
			compatible = "simple-framebuffer";
			reg = <0 0xbe000000 0 (${STRIDE:-4864} * 1600)>;
			width = <1200>;
			height = <1600>;
			stride = <${STRIDE:-4864}>;
			format = "a8r8g8b8";
			panel = <&panel>;
		};
	};
};
DTS
dtc -q -I dts -O dtb -o $d/q.dtb $d/q.dts
timeout ${TMO:-40} qemu-system-aarch64 -M virt -cpu cortex-a76 -smp 2 -m 2048 -nographic \
    -kernel "$img" -dtb $d/q.dtb -append "console=ttyAMA0 earlycon panic=0 ignore_loglevel drm.debug=0x2 ${EXTRA:-}" || true
