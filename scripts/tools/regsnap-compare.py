#!/usr/bin/env python3
"""Compare TOPRGU/DBGTOP snapshots taken right before the PSCI reset.

  regsnap-compare.py ARCHIVE-DIR...

Each ARCHIVE-DIR is a boot archive (scripts/tools/fetch-boot-archive.sh);
the snapshot of the reboot that started that boot is in
shutdown-trace-prev.bin (test kernel booted) or shutdown-trace.bin (proven
kernel booted), at +0x800 (TOPRGU 0x10007000..) and +0xc00 (DBGTOP
0x1000d000..); the reset kind is the archive's log-store wdt_status.
Prints, for every register that differs between snapshots, its value per
reset kind. See docs/tracing.md and patches/debug/0004.
"""
import collections
import os
import re
import struct
import sys

rows = []
for d in sys.argv[1:]:
    log = open(os.path.join(d, "logstore.txt"), errors="replace").read()
    m = re.search(r"wdt_status: (0x[0-9a-fA-F]+)", log)
    kind = m.group(1) if m else "?"
    kernel = open(os.path.join(d, "uname")).read().split()[2] if os.path.exists(os.path.join(d, "uname")) else ""
    f = "shutdown-trace-prev.bin" if "opensol" in kernel else "shutdown-trace.bin"
    p = os.path.join(d, f)
    if not os.path.exists(p):
        continue
    b = open(p, "rb").read()
    rgu = struct.unpack_from("<64I", b, 0x800)
    dbg = struct.unpack_from("<32I", b, 0xC00)
    if not any(rgu):
        continue
    rows.append((kind, os.path.basename(d.rstrip("/")), rgu, dbg))

print("%d snapshots: %s" % (len(rows), dict(collections.Counter(r[0] for r in rows))))
for name, idx, n in (("TOPRGU 0x10007000", 2, 64), ("DBGTOP 0x1000d000", 3, 32)):
    for i in range(n):
        vals = collections.defaultdict(collections.Counter)
        for r in rows:
            vals[r[0]][r[idx][i]] += 1
        allv = set(v for c in vals.values() for v in c)
        if len(allv) > 1:
            print("%s +%#05x: %s" % (name, i * 4, "; ".join(
                "%s: %s" % (k, ", ".join("%#x×%d" % (v, c) for v, c in sorted(cnt.items())))
                for k, cnt in sorted(vals.items()))))
