#!/usr/bin/env python3
"""Decode a raw ramoops region dump (persistent_ram_zone layout, ecc=0).

  ramoops-decode.py DUMP [--mem-size 0xe0000] [--console 0x80000]
                         [--pmsg 0x10000] [--ftrace 0x1000] [--record 0x40000]
                         [--zone console|dmesg|pmsg|ftrace|all] [--info]
                         [--system-map System.map] [--tail N]

--zone ftrace decodes pstore function-trace records (ip, parent ip, CPU,
timestamp; CONFIG_PSTORE_FTRACE + pstore.record_ftrace=1), oldest first,
symbolised with --system-map; --tail limits to the last N records.

Defaults are LK's ramoops parameters on the DC-1 (ftrace_size is the kernel
default, 4 KiB). Zones in order: dmesg records, console, ftrace, pmsg. Each
zone: u32 sig 'DBGC' (0x43474244), u32 start, u32 size, then the ring.
The ring is printed oldest first (start..size wraps). See docs/tracing.md.
"""
import argparse
import struct
import sys

SIG = 0x43474244


def num(s):
    return int(s, 0)


ap = argparse.ArgumentParser()
ap.add_argument("dump")
ap.add_argument("--mem-size", type=num, default=0xE0000)
ap.add_argument("--console", type=num, default=0x80000)
ap.add_argument("--pmsg", type=num, default=0x10000)
ap.add_argument("--ftrace", type=num, default=0x1000)
ap.add_argument("--record", type=num, default=0x40000)
ap.add_argument("--zone", default="console")
ap.add_argument("--info", action="store_true")
ap.add_argument("--system-map")
ap.add_argument("--tail", type=int, default=0)
a = ap.parse_args()

d = open(a.dump, "rb").read()
dump_sz = a.mem_size - a.console - a.ftrace - a.pmsg
zones = []
off = 0
cnt = dump_sz // a.record if a.record else 0
for i in range(cnt):
    zsz = (dump_sz // cnt) & ~1
    zones.append(("dmesg%d" % i, off, zsz))
    off += zsz
off = dump_sz
for name, sz in (("console", a.console), ("ftrace", a.ftrace), ("pmsg", a.pmsg)):
    if sz:
        zones.append((name, off, sz))
    off += sz


def ring(off, sz):
    sig, start, size = struct.unpack_from("<III", d, off)
    buf = d[off + 12: off + sz]
    cap = len(buf)
    ok = sig == SIG and start <= cap and size <= cap
    if not ok:
        return sig, start, size, None
    data = buf[start:] + buf[:start] if size == cap else buf[:size]
    return sig, start, size, data


for name, off, sz in zones:
    sig, start, size, data = ring(off, sz)
    if a.info:
        print("%-8s +%#07x size %#07x sig %#010x start %#x used %#x %s" % (
            name, off, sz, sig, start, size, "" if data is not None else "INVALID"))
        continue
    if a.zone == "ftrace" and name == "ftrace":
        if data is None:
            sys.exit("[ftrace: no valid header]")
        syms = []
        if a.system_map:
            for line in open(a.system_map):
                f = line.split()
                if len(f) >= 3 and f[1] in "tTwW":
                    syms.append((int(f[0], 16), f[2]))
            syms.sort()
        import bisect
        addrs = [x for x, _ in syms]
        def sym(v):
            i = bisect.bisect_right(addrs, v) - 1
            return "%s+%#x" % (syms[i][1], v - syms[i][0]) if i >= 0 else "%#x" % v
        n = len(data) // 24
        recs = [struct.unpack_from("<QQQ", data, i * 24) for i in range(n)]
        if a.tail:
            recs = recs[-a.tail:]
        for ip, pip, ts in recs:
            print("cpu%d %14d  %-48s <- %s" % (ts & 0xff, ts >> 8, sym(ip), sym(pip)))
        continue
    if a.zone in ("all", name) or (a.zone == "dmesg" and name.startswith("dmesg")):
        if data is None:
            print("[%s: no valid header]" % name, file=sys.stderr)
            continue
        sys.stdout.buffer.write(data)
