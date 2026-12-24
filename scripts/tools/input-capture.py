#!/usr/bin/env python3
"""Summarise input events from named devices over a time window (no evtest).

  input-capture.py SECONDS NAME-SUBSTRING [NAME-SUBSTRING...]

For each /dev/input/event* whose name contains one of the substrings, prints
event counts per type/code and min/max of every ABS axis seen. Run as root.
"""
import glob
import os
import select
import struct
import sys
import time

EV = {0: "SYN", 1: "KEY", 3: "ABS", 4: "MSC"}
ABS = {0: "X", 1: "Y", 24: "PRESSURE", 25: "DISTANCE", 26: "TILT_X", 27: "TILT_Y",
       47: "MT_SLOT", 53: "MT_POSITION_X", 54: "MT_POSITION_Y", 57: "MT_TRACKING_ID"}
KEY = {320: "BTN_TOOL_PEN", 321: "BTN_TOOL_RUBBER", 330: "BTN_TOUCH", 331: "BTN_STYLUS",
       332: "BTN_STYLUS2", 325: "BTN_TOOL_FINGER", 333: "BTN_TOOL_DOUBLETAP"}
FMT = "llHHi"
SZ = struct.calcsize(FMT)

secs = float(sys.argv[1])
want = sys.argv[2:]
devs = {}
for path in sorted(glob.glob("/sys/class/input/event*")):
    name = open(path + "/device/name").read().strip()
    if any(w.lower() in name.lower() for w in want):
        devs[os.open("/dev/input/" + os.path.basename(path), os.O_RDONLY | os.O_NONBLOCK)] = name
if not devs:
    sys.exit("no matching input devices")
print("capturing %.0f s from: %s" % (secs, ", ".join(devs.values())), flush=True)
stats = {fd: {} for fd in devs}
end = time.time() + secs
while time.time() < end:
    r, _, _ = select.select(list(devs), [], [], max(0, end - time.time()))
    for fd in r:
        data = os.read(fd, SZ * 64)
        for i in range(0, len(data) - SZ + 1, SZ):
            _, _, t, c, v = struct.unpack_from(FMT, data, i)
            if t == 0:
                continue
            name = EV.get(t, str(t)) + ":" + (ABS.get(c, str(c)) if t == 3 else KEY.get(c, str(c)) if t == 1 else str(c))
            s = stats[fd].setdefault(name, [0, v, v])
            s[0] += 1
            s[1], s[2] = min(s[1], v), max(s[2], v)
for fd, name in devs.items():
    print("==", name)
    if not stats[fd]:
        print("   (no events)")
    for k in sorted(stats[fd]):
        n, lo, hi = stats[fd][k]
        print("   %-24s n=%-6d min=%-7d max=%d" % (k, n, lo, hi))
