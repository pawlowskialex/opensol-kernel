#!/usr/bin/env python3
"""Measure touch/pen/accelerometer frames against the glass (no evtest).

  orient-probe.py SECONDS

Prints, with timestamps relative to start:
  - every touch-down / pen-contact position (raw kernel coordinates), with
    the axis ranges, as fractions of each axis (0,0 = the axis origin);
  - the accelerometer vector (raw x/y/z and the mount-matrix-applied
    device-frame vector) once per second.
Run as root while the owner follows a scripted sequence.
"""
import array
import fcntl
import glob
import os
import select
import struct
import sys
import time

FMT, SZ = "llHHi", struct.calcsize("llHHi")
EVIOCGABS = lambda a: 0x80184540 + a  # struct input_absinfo, 6 x s32


def absinfo(fd, axis):
    buf = array.array("i", [0] * 6)
    fcntl.ioctl(fd, EVIOCGABS(axis), buf)
    return buf[1], buf[2]  # min, max


secs = float(sys.argv[1])
devs = {}
for path in sorted(glob.glob("/sys/class/input/event*")):
    name = open(path + "/device/name").read().strip()
    if "ilitek" in name or "2D1F" in name:
        fd = os.open("/dev/input/" + os.path.basename(path), os.O_RDONLY | os.O_NONBLOCK)
        kind = "touch" if "ilitek" in name else "pen"
        ax = (53, 54) if kind == "touch" else (0, 1)
        devs[fd] = dict(kind=kind, ax=ax, rng=[absinfo(fd, a) for a in ax], x=None, y=None, down=False)
        print("%s: X range %s, Y range %s" % (kind, *devs[fd]["rng"]))
iio = [d for d in glob.glob("/sys/bus/iio/devices/iio:device*") if open(d + "/name").read().strip() == "mc3416"][0]
mm = [[float(v) for v in row.split(",")] for row in open(iio + "/in_mount_matrix").read().strip().split(";")]
print("mount matrix", mm, flush=True)

t0 = time.time()
next_acc = t0
while time.time() - t0 < secs:
    if time.time() >= next_acc:
        raw = [int(open(f"{iio}/in_accel_{a}_raw").read()) for a in "xyz"]
        dev = [sum(mm[i][j] * raw[j] for j in range(3)) / 16384 for i in range(3)]
        print("%5.1fs accel raw=%s  device(g)=[%+.2f %+.2f %+.2f]" % (time.time() - t0, raw, *dev), flush=True)
        next_acc += 1
    r, _, _ = select.select(list(devs), [], [], 0.2)
    for fd in r:
        d = devs[fd]
        data = os.read(fd, SZ * 64)
        for i in range(0, len(data) - SZ + 1, SZ):
            _, _, t, c, v = struct.unpack_from(FMT, data, i)
            if t == 3 and c == d["ax"][0]:
                d["x"] = v
            elif t == 3 and c == d["ax"][1]:
                d["y"] = v
            elif t == 1 and c == 330:  # BTN_TOUCH
                d["down"] = bool(v)
                d["report"] = bool(v)
            elif t == 0 and d.pop("report", False) and d["x"] is not None:
                (x0, x1), (y0, y1) = d["rng"]
                print("%5.1fs %s DOWN at x=%d y=%d  (fx=%.2f fy=%.2f)" % (
                    time.time() - t0, d["kind"], d["x"], d["y"],
                    (d["x"] - x0) / (x1 - x0), (d["y"] - y0) / (y1 - y0)), flush=True)
