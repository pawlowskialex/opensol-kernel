#!/usr/bin/env python3
"""Run one command in the dc-1-pmos initramfs debug shell over the USB ACM port.

  dc1-serial.py /dev/cu.usbmodemdc1_system3 'dmesg' [wait-seconds]

When a test kernel can't mount root, the initramfs keeps petting the watchdog
(no fallback to slot a) and offers a root shell on the gadget's second ACM
port. Use it to pull dmesg, then reboot with
'echo 1 > /proc/sys/kernel/sysrq; echo b > /proc/sysrq-trigger' (once per
remaining slot try) instead of a power-key hold.
"""
import os, sys, time, termios
dev, cmd, wait = sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 10
fd = os.open(dev, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
a = termios.tcgetattr(fd); a[3] &= ~(termios.ECHO | termios.ICANON); termios.tcsetattr(fd, termios.TCSANOW, a)
try:
    while True: os.read(fd, 65536)
except BlockingIOError: pass
os.write(fd, (cmd + "; echo __END__\n").encode())
t = time.time(); out = b""
while time.time() - t < wait:
    try:
        d = os.read(fd, 65536); out += d
        if b"__END__\r\n" in out.split(b"; echo __END__",1)[-1]: break
    except BlockingIOError: time.sleep(0.05)
sys.stdout.buffer.write(out)
