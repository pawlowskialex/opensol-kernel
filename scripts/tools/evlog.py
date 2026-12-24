#!/usr/bin/env python3
"""Log evdev events from several input devices with timestamps (root).

  evlog.py SECONDS /dev/input/eventN [...] > log

One line per event: monotonic time, device, type, code, value (names for
the common ones). SYN_REPORT lines are left out; touch slots and tracking
IDs are kept, so the number of simultaneous contacts can be read back.
"""
import os
import select
import struct
import sys
import time

EV = {0: "SYN", 1: "KEY", 3: "ABS", 5: "SW"}
ABS = {0x2F: "MT_SLOT", 0x39: "MT_TRACKING_ID", 0x35: "MT_X", 0x36: "MT_Y", 0x30: "MT_TOUCH_MAJOR",
       0x3A: "MT_PRESSURE", 0x00: "X", 0x01: "Y", 0x18: "PRESSURE"}
SW = {0: "LID", 1: "TABLET_MODE"}
fmt = "llHHi"
size = struct.calcsize(fmt)
end = time.monotonic() + float(sys.argv[1])
fds = {os.open(p, os.O_RDONLY | os.O_NONBLOCK): p for p in sys.argv[2:]}
while time.monotonic() < end:
    r, _, _ = select.select(list(fds), [], [], 1)
    for fd in r:
        data = os.read(fd, size * 64)
        for i in range(0, len(data) - size + 1, size):
            sec, usec, typ, code, val = struct.unpack(fmt, data[i:i + size])
            if typ == 0:
                continue
            name = ABS.get(code) if typ == 3 else SW.get(code) if typ == 5 else code
            print("%d.%06d %s %s %s %d" % (sec, usec, fds[fd], EV.get(typ, typ), name, val), flush=True)
