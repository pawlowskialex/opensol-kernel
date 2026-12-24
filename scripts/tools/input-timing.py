#!/usr/bin/env python3
"""Report rate and jitter of input devices (time between SYN_REPORTs).

  input-timing.py SECONDS        (root; all /dev/input/event* devices)

Per device that reported: number of reports while in motion, the median
interval and rate, p10/p90/max interval, and how many gaps exceeded 2x the
median. Gaps over 200 ms count as pauses (finger lifted) and are skipped.
"""
import glob, os, select, struct, sys, time, fcntl

secs = float(sys.argv[1]) if len(sys.argv) > 1 else 30
EVSZ = struct.calcsize("llHHi")
fds = {}
for p in sorted(glob.glob("/dev/input/event*")):
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        continue
    buf = bytearray(256)
    try:
        n = fcntl.ioctl(fd, 0x80ff4506, buf)  # EVIOCGNAME(255)
        name = buf[:n].split(b"\0")[0].decode(errors="replace")
    except OSError:
        name = p
    fds[fd] = [name, []]
end = time.monotonic() + secs
while time.monotonic() < end:
    r, _, _ = select.select(list(fds), [], [], 0.5)
    for fd in r:
        data = os.read(fd, EVSZ * 64)
        for i in range(0, len(data) - EVSZ + 1, EVSZ):
            sec, usec, typ, code, val = struct.unpack("llHHi", data[i:i + EVSZ])
            if typ == 0 and code == 0:
                fds[fd][1].append(sec + usec / 1e6)
for name, ts in fds.values():
    iv = sorted((b - a) * 1000 for a, b in zip(ts, ts[1:]) if b - a < 0.2)
    if len(iv) < 10:
        continue
    n = len(iv); med = iv[n // 2]
    big = sum(1 for x in iv if x > 2 * med)
    print(f"{name}: {n} intervals, median {med:.2f} ms ({1000 / med:.0f} Hz), "
          f"p10 {iv[n // 10]:.2f} p90 {iv[n * 9 // 10]:.2f} max {iv[-1]:.1f} ms, >2x median: {big}")
