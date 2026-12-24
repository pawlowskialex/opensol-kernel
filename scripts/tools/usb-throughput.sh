#!/bin/bash
# USB gadget throughput over SSH on the cable (ECM): 64 MiB up (Mac -> tablet)
# and 64 MiB down, with the MUSB interrupt count of each direction.
# Needs the tablet in device mode on the Mac (DC1_USB=1 scripts/dc1 works).
cd "$(dirname "$0")/../.."
S() { DC1_USB=1 scripts/dc1 "$@"; }
now() { python3 -c 'import time; print(time.time())'; }
irq() { S "awk '/musb/ {s=0; for (i=2; i<=9; i++) s+=\$i; print s}' /proc/interrupts" | head -1; }
a=$(irq); t0=$(now)
dd if=/dev/zero bs=1M count=64 2>/dev/null | S 'cat > /dev/null'
t1=$(now); b=$(irq)
python3 -c "d=$t1-$t0; print(f'up   {67.108864/d:.1f} MB/s  irqs/MiB {($b-$a)/64:.0f}')"
a=$(irq); t0=$(now)
S 'head -c 67108864 /dev/zero' > /dev/null
t1=$(now); b=$(irq)
python3 -c "d=$t1-$t0; print(f'down {67.108864/d:.1f} MB/s  irqs/MiB {($b-$a)/64:.0f}')"
