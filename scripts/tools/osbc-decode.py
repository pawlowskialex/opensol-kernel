#!/usr/bin/env python3
"""Decode the debug shutdown breadcrumbs (patches/debug/0001, docs/tracing.md).

  osbc-decode.py shutdown-trace.bin

Prints the ring of the last reboot steps, oldest first. Steps: 1 reboot
notifiers, 2 device_shutdown start, 3 device shutdown begins (device name),
4 device shutdown ended, 5 devices done, 6 syscore_shutdown, 7
machine_restart, 8 restart handlers called, 9 restart handlers returned
(i.e. the reboot failed); with patches/debug/0003 also 10 PSCI SYSTEM_RESET
called, 11 PSCI returned (with its result), 12 mtk_wdt_restart entered.
The last entry is where the reboot stopped.
"""
import struct
import sys

d = open(sys.argv[1], "rb").read()
magic, seq, last, _ = struct.unpack_from("<4I", d, 0)
if magic != 0x4448534F:
    sys.exit("no OSHD record")
ents = []
for i in range(32):
    s, step, cpu, _, ns = struct.unpack_from("<4IQ", d, 16 + i * 64)
    name = d[16 + i * 64 + 24:16 + i * 64 + 64].split(b"\0")[0].decode(errors="replace")
    if s:
        ents.append((s, step, cpu, ns, name))
ents.sort()
print("seq %d, last step %d" % (seq, last))
for s, step, cpu, ns, name in ents:
    print("%5d  step %d  cpu%d  %12.6f s  %s" % (s, step, cpu, ns / 1e9, name))
