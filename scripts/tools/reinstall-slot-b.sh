#!/usr/bin/env bash
# Reinstall a known-good boot image on boot_b and mark slot b successful
# (the installed state, docs/dev-loop.md), e.g. after test
# kernels replaced it:
#   reinstall-slot-b.sh IMAGE RELEASE
# e.g. device-data/backups/boot_b-uboot7-opensol83.img (the installed U-Boot)
# and the daily kernel's release (docs/dev-loop.md "Switching kernels").
# Goes to slot a first, writes and verifies boot_b, boots it with 2 tries and
# marks it successful only if RELEASE came up with a live panel (TE).
set -uo pipefail
cd "$(dirname "$0")/../.."
dc1() { scripts/dc1 "$@"; }
wait_rel() { local end=$((SECONDS+420)); while [ $SECONDS -lt $end ]; do r=$(dc1 'uname -r' 2>/dev/null) && { echo "$r"; return 0; }; sleep 8; done; return 1; }
[ $# -eq 2 ] || { echo "usage: $0 IMAGE RELEASE" >&2; exit 2; }
img=$1 rel=$2
[ -f "$img" ] || { echo "no image $img" >&2; exit 2; }
want=$(shasum -a 256 $img | cut -d' ' -f1)
echo "1: to slot a"; dc1 'sudo dc1-slotctl prefer a && sudo systemctl reboot' >/dev/null 2>&1; sleep 35
r=$(wait_rel) && [ "$r" = 7.2.0-rc5 ] || { echo "not on slot a ($r)"; exit 1; }
echo "2: write boot_b"
gzip -1 -c $img | dc1 'cat > /tmp/b29.img.gz'
dc1 "set -e; gunzip -c /tmp/b29.img.gz > /tmp/b29.img
  [ \$(sha256sum /tmp/b29.img | cut -d' ' -f1) = $want ] || { echo upload corrupted; exit 1; }
  dev=\$(readlink -f /dev/disk/by-partlabel/boot_b)
  sudo dd if=/tmp/b29.img of=\$dev bs=1M conv=fsync status=none
  [ \$(sudo head -c \$(stat -c %s /tmp/b29.img) \$dev | sha256sum | cut -d' ' -f1) = $want ] || { echo READBACK MISMATCH; exit 1; }
  rm -f /tmp/b29.img /tmp/b29.img.gz
  echo $rel | sudo tee /var/lib/dc1/opensol-expected-release >/dev/null
  sudo dc1-slotctl arm b --tries 2; sudo dc1-slotctl status" || exit 1
echo "3: boot slot b"; dc1 'sudo systemctl reboot' >/dev/null 2>&1; sleep 35
r=$(wait_rel); echo "running $r"
[ "$r" = "$rel" ] || { echo "$rel did not come up"; exit 1; }
# One sample can fall into GNOME's startup (198 seen on 2026-12-17 right
# after the login; 472 seconds later), so retry a few times.
for try in 1 2 3 4; do
    te=$(dc1 'sudo timeout 2 gpiomon -c gpiochip0 83 2>/dev/null | wc -l'); echo "TE/2s $te"
    [ "$te" -gt 200 ] && break
    sleep 10
done
[ "$te" -gt 200 ] || { echo "panel not live; not marking successful"; exit 1; }
dc1 'sudo dc1-slotctl mark-successful b; sudo dc1-slotctl status'
