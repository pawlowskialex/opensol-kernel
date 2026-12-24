#!/bin/sh
# Test install/opensol-install against fake partitions, in an Alpine container:
#   docker run --rm -v "$PWD:/opensol:ro" -v DC1PMOS:/pmos:ro -v RELEASE:/rel:ro \
#       -v BOOTIMG:/base.img:ro alpine:edge sh /opensol/scripts/tests/installer-test.sh
# DC1PMOS = a dc-1-pmos checkout, RELEASE = an unpacked opensol release,
# BOOTIMG = dc-1-pmos's jagar-boot.img.
set -eu
apk add -q python3 gcc musl-dev openrc coreutils >/dev/null
gcc -o /usr/sbin/dc1-slotctl /pmos/aports/dc1-base/dc1-slotctl.c /pmos/aports/dc1-base/dc1-misc.c
R=/tmp/root; export OPENSOL_ROOT=$R DC1_SYSBLOCK=$R/sys/class/block DC1_DEVDIR=$R/dev
fails=0
ok() { echo "ok    $1"; }
bad() { echo "FAIL  $1"; fails=$((fails + 1)); }
t() { n=$1; shift; if "$@" >/tmp/log 2>&1; then ok "$n"; else bad "$n"; sed 's/^/      /' /tmp/log; fi; }
tn() { n=$1; want=$2; shift 2; if "$@" >/tmp/log 2>&1; then bad "$n (succeeded)"; elif grep -q "$want" /tmp/log; then ok "$n"; else bad "$n"; sed 's/^/      /' /tmp/log; fi; }
# inst RELEASE_STRING ARGS...: the installer as seen under that kernel
inst() {
	local as=$1; shift
	python3 -c "import os,sys,runpy
u=os.uname(); f=type('U',(),dict(release='$as'))
os.uname=lambda: f
sys.argv=['opensol-install']+sys.argv[1:]
runpy.run_path('${D:-/rel}/opensol-install', run_name='__main__')" "$@"
}
bcb() { python3 - "$1" "$2" <<'P'
import struct, sys, zlib
b = bytearray(32); b[:4] = b"_a\0\0"; b[4:8] = b"BCAB"; b[8] = 1; b[9] = 2
b[12], b[14] = int(sys.argv[1], 0), int(sys.argv[2], 0)
b[28:] = struct.pack("<I", zlib.crc32(b[:28]))
import os
p = os.environ["OPENSOL_ROOT"] + "/dev/sdc1"
d = bytearray(1 << 19); d[2048:2080] = b; open(p, "wb").write(d)
P
}
part() { mkdir -p "$DC1_SYSBLOCK/$1"; printf 'DEVNAME=%s\nPARTNAME=%s\n' "$1" "$2" >"$DC1_SYSBLOCK/$1/uevent"; echo "$3" >"$DC1_SYSBLOCK/$1/size"; }
fresh() {
	rm -rf $R; mkdir -p $R/dev $R/run $R/boot $R/lib/modules $R/usr/libexec $R/proc/device-tree
	printf 'daylight,jagar\0mediatek,mt8781\0' >$R/proc/device-tree/compatible
	cp /pmos/aports/dc1-base/dc1-boot-sync $R/usr/libexec/
	part sdc1 misc 1024; part sdc26 boot_a 131072; part sdc48 boot_b 131072
	cp /base.img $R/dev/sdc26; head -c 67108864 /dev/urandom >$R/dev/sdc48
	bcb 0x8f 0x0e      # a: priority 15, proven; b: priority 14, never booted
}
sum() { sha256sum "$1" | cut -d' ' -f1; }
state() { dc1-slotctl status | tr -s ' \n' ' '; }

fresh; A=$(sum $R/dev/sdc26); B=$(sum $R/dev/sdc48); M=$(sum $R/dev/sdc1)
t  "check" inst 7.4.0-rc6 check
[ "$M$B" = "$(sum $R/dev/sdc1)$(sum $R/dev/sdc48)" ] && [ ! -e $R/boot/opensol ] && ok "check changes nothing" || bad "check changes nothing"
t  "install" inst 7.4.0-rc6 install --yes
[ "$A" = "$(sum $R/dev/sdc26)" ] && ok "dc-1-pmos slot untouched" || bad "dc-1-pmos slot untouched"
state | grep -q 'active=b.*slot a: pri=14 tries=0 ok=1.*slot b: pri=15 tries=2 ok=0' && ok "slot b armed, slot a proven" || { bad "slot state"; state; }
t  "boot image is well-formed" python3 -I /opensol/scripts/bootimg.py info $R/dev/sdc48
grep -q 'U-Boot 20' /tmp/log && grep -q 'FIT      @0x400000' /tmp/log && ok "U-Boot and fallback kernel in slot b" || bad "slot b content"
for f in Image mt8781-daylight-dc1.dtb initramfs.lz4 release; do [ -s $R/boot/opensol/$f ] || bad "missing $f"; done
rel=$(cat /rel/release); [ -d "$R/lib/modules/$rel/kernel" ] && ok "modules" || bad "modules"
tn "confirm needs opensol running" "not the running kernel" inst 7.4.0-rc6 confirm
t  "confirm" inst "$rel" confirm
state | grep -q 'slot b: pri=15 tries=0 ok=1' && ok "slot b proven" || { bad "slot b proven"; state; }
tn "update refused on opensol" "run this from dc-1-pmos" inst "$rel" install --yes
tn "uninstall refused on opensol" "boot dc-1-pmos first" inst "$rel" uninstall --yes
dc1-slotctl prefer a >/dev/null
t  "update from dc-1-pmos" inst 7.4.0-rc6 install --yes
state | grep -q 'slot b: pri=15 tries=2 ok=0' && ok "update can fall back" || { bad "update can fall back"; state; }
t  "uninstall" inst 7.4.0-rc6 uninstall --yes
[ "$A$B" = "$(sum $R/dev/sdc26)$(sum $R/dev/sdc48)" ] && ok "both slots as before" || bad "both slots as before"
state | grep -q 'active=a.*slot a: pri=15 tries=0 ok=1' && ok "dc-1-pmos boots" || { bad "dc-1-pmos boots"; state; }
[ -z "$(find $R/boot $R/lib/modules $R/etc -mindepth 1 -type f 2>/dev/null)" ] && ok "no files left" || { bad "files left"; find $R/boot $R/etc -type f; }

# dc-1-pmos on slot b instead
fresh; mv $R/dev/sdc26 $R/dev/x; mv $R/dev/sdc48 $R/dev/sdc26; mv $R/dev/x $R/dev/sdc48; bcb 0x0e 0x8f; B=$(sum $R/dev/sdc48)
t  "install, dc-1-pmos on slot b" inst 7.4.0-rc6 install --yes
[ "$B" = "$(sum $R/dev/sdc48)" ] && state | grep -q 'active=a.*slot a: pri=15 tries=2' && ok "goes to slot a" || { bad "goes to slot a"; state; }

fresh; echo 65536 >$DC1_SYSBLOCK/sdc48/size
tn "wrong partition size" "expected 67108864" inst 7.4.0-rc6 install --yes
fresh; part sdc99 boot_b 131072
tn "ambiguous partition" "expected exactly one" inst 7.4.0-rc6 install --yes
fresh; bcb 0x1f 0x0e
tn "no proven slot" "marked as booting successfully" inst 7.4.0-rc6 install --yes
fresh; mkdir -p $R/boot/extlinux; echo mine >$R/boot/extlinux/extlinux.conf
tn "foreign extlinux.conf" "not written by this installer" inst 7.4.0-rc6 install --yes
fresh; printf 'other,board\0' >$R/proc/device-tree/compatible
tn "other device" "not a Daylight DC-1" inst 7.4.0-rc6 install --yes
fresh; cp -r /rel /tmp/broken; echo x >>/tmp/broken/Image; B=$(sum $R/dev/sdc48)
D=/tmp/broken; tn "damaged download" "missing or damaged" inst 7.4.0-rc6 install --yes; D=
[ "$B" = "$(sum $R/dev/sdc48)" ] && ok "refusals write nothing" || bad "refusals write nothing"

# The OpenRC guard, with the real service script and the real openrc-run
mkdir -p /run/openrc /usr/libexec; touch /run/openrc/softlevel
sed 's/need localmount net/true/' /pmos/aports/dc1-base/dc1-boot-sync.initd >/etc/init.d/dc1-boot-sync
chmod +x /etc/init.d/dc1-boot-sync
sed 's|^VMLINUZ=.*|VMLINUZ=/etc/hostname; echo ran >/tmp/ran|' /pmos/aports/dc1-base/dc1-boot-sync >/usr/libexec/dc1-boot-sync
sed -i 's|^main() {|main() { echo ran >/tmp/main-ran|' /usr/libexec/dc1-boot-sync; chmod +x /usr/libexec/dc1-boot-sync
cp /rel/files/openrc-boot-sync.conf /etc/conf.d/dc1-boot-sync
printf '#!/bin/sh\necho ${FAKE_REL}\n' >/usr/local/bin/uname; chmod +x /usr/local/bin/uname
sed -i "s|\$(uname -r)|\$(cat /tmp/rel)|" /etc/conf.d/dc1-boot-sync; rm /usr/local/bin/uname
echo "$rel" >/tmp/rel; rm -f /tmp/main-ran /run/dc1-boot-sync.pending
rc-service dc1-boot-sync start >/tmp/log 2>&1 || true
[ -e /tmp/ran ] && [ ! -e /tmp/main-ran ] && [ -e /run/dc1-boot-sync.pending ] && ok "boot-sync stands back on opensol" || { bad "boot-sync on opensol"; cat /tmp/log; }
rc-service dc1-boot-sync zap >/dev/null 2>&1 || true
echo 7.4.0-rc6 >/tmp/rel; rm -f /run/dc1-boot-sync.pending
rc-service dc1-boot-sync start >/tmp/log 2>&1 || true
[ -e /tmp/main-ran ] && ok "boot-sync runs on dc-1-pmos" || { bad "boot-sync on dc-1-pmos"; cat /tmp/log; }
echo "$fails failed"; [ $fails = 0 ]
