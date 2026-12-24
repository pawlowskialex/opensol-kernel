#!/usr/bin/env bash
# Install a built kernel as the daily kernel on the DC-1 (owner's OK first):
#   install-daily-kernel.sh NEW PREVIOUS [TITLE]
# e.g. install-daily-kernel.sh opensol120 opensol119 "review rework 2"
#
# NEW must have been test-booted (boot-trials.sh), so that its modules are in
# /lib/modules on the tablet. Copies Image + DTB from /work/out/NEW (Docker
# volume) to the ESP (/efi/NEW/ + loader entry, made the default) and to
# /boot/opensol (extlinux fallback); PREVIOUS (the current daily kernel)
# becomes the "previous" entry in both; any other opensolNNN entries and
# directories are removed. The initramfs is copied from PREVIOUS. Refuses to
# run if the modules are missing, /boot/opensol is not PREVIOUS, or the
# default extlinux entry carries *_ignore_unused/jagar flags.
# Afterwards run (it reboots and marks slot b successful if NEW comes up):
#   scripts/tools/reinstall-slot-b.sh device-data/backups/boot_b-uboot8-opensol83.img 7.4.0-rc2-NEW+
#   scripts/tools/accept-trials.sh 7.4.0-rc2-NEW+ 10
# and update docs/dev-loop.md.
set -euo pipefail
cd "$(dirname "$0")/../.."
N=${1:?new kernel name} P=${2:?previous (current daily) kernel name} T=${3:-}
REL=$(docker run --rm -v opensol-work:/work:ro opensol-env:latest cat "/work/out/$N/release")
echo "installing $N ($REL), previous $P"
docker run --rm -v opensol-work:/work:ro opensol-env:latest \
    bash -c "cd /work/out/$N && tar -c Image dtbs/mt8781-daylight-dc1.dtb" |
    scripts/dc1 "rm -rf /tmp/inst-$N && mkdir /tmp/inst-$N && tar -x -C /tmp/inst-$N"
scripts/dc1 "sudo sh -s" <<EOF
set -eu
N=$N P=$P REL=$REL S=/tmp/inst-$N TITLE="$N${T:+ ($T)}"
OPTS="console=tty0 loglevel=7 log_buf_len=2m ramoops.mem_address=0x9f670000 ramoops.mem_size=0x100000 ramoops.console_size=0x80000 ramoops.record_size=0x40000 ramoops.pmsg_size=0x10000 ramoops.ftrace_size=0x1000 cma=256M@0-4G"
[ -d /lib/modules/\$REL ] || { echo "no modules for \$REL (test-boot it first)"; exit 1; }
grep -A6 '^label opensol\$' /boot/extlinux/extlinux.conf | grep append | grep -q -E 'ignore_unused|jagar' && { echo "unexpected flags in the default extlinux entry"; exit 1; }
cmp /efi/\$P/Image /boot/opensol/Image || { echo "/boot/opensol is not \$P"; exit 1; }
# ESP
mkdir -p /efi/\$N
cp \$S/Image /efi/\$N/Image
cp \$S/dtbs/mt8781-daylight-dc1.dtb /efi/\$N/mt8781-daylight-dc1.dtb
cp /efi/\$P/initramfs.lz4 /efi/\$N/initramfs.lz4
printf 'title   %s\nversion %s\nlinux   /%s/Image\ninitrd  /%s/initramfs.lz4\ndevicetree /%s/mt8781-daylight-dc1.dtb\noptions %s\n' \
    "\$TITLE" "\$REL" "\$N" "\$N" "\$N" "\$OPTS" > /efi/loader/entries/\$N.conf
sed -i "s/^title .*/title   \$P (previous)/" /efi/loader/entries/\$P.conf
sed -i "s/^default .*/default \$N.conf/" /efi/loader/loader.conf
for e in /efi/loader/entries/opensol*.conf; do b=\$(basename \$e .conf); [ \$b = \$N ] || [ \$b = \$P ] || { rm -f \$e; rm -rf /efi/\$b; }; done
# extlinux fallback on userdata
for d in /boot/opensol[0-9]*; do [ "\$(basename \$d)" = \$P ] || rm -rf \$d; done
cp -a /boot/opensol /boot/\$P.new && rm -rf /boot/\$P && mv /boot/\$P.new /boot/\$P
cp \$S/Image /boot/opensol/Image; cp \$S/dtbs/mt8781-daylight-dc1.dtb /boot/opensol/mt8781-daylight-dc1.dtb
rm -f /boot/extlinux/extlinux.conf.opensol*; cp /boot/extlinux/extlinux.conf /boot/extlinux/extlinux.conf.\$P
cat > /boot/extlinux/extlinux.conf <<E
# opensol on the Daylight DC-1: read by U-Boot's sysboot (uboot/README.md),
# the fallback when the ESP (systemd-boot) can't be booted.
default opensol
timeout 0

label opensol
	menu label \$TITLE
	kernel /boot/opensol/Image
	fdt /boot/opensol/mt8781-daylight-dc1.dtb
	initrd /boot/opensol/initramfs.lz4
	append \$OPTS

label \$P
	menu label \$P (previous)
	kernel /boot/\$P/Image
	fdt /boot/\$P/mt8781-daylight-dc1.dtb
	initrd /boot/\$P/initramfs.lz4
	append \$OPTS
E
sync; rm -rf \$S
echo "== installed"; sha256sum /efi/\$N/* /boot/opensol/* | cut -c1-12,65-
cat /efi/loader/loader.conf; ls /efi /efi/loader/entries /boot | tr "\n" " "; echo
EOF
echo "next: scripts/tools/reinstall-slot-b.sh device-data/backups/boot_b-uboot8-opensol83.img $REL"
