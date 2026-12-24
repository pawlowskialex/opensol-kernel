#!/usr/bin/env python3
"""Read-only byte dump of an I2C register range (no i2c-tools on the device).

  i2c-dump.py BUS ADDR-HEX [START-HEX [END-HEX]]     (run as root)

Prints 16 bytes per row; registers that fail to read show as "--".
"""
import ctypes, fcntl, os, sys
I2C_SLAVE_FORCE, I2C_SMBUS = 0x0706, 0x0720
class data(ctypes.Union): _fields_ = [("byte", ctypes.c_uint8), ("word", ctypes.c_uint16), ("block", ctypes.c_uint8 * 34)]
class args(ctypes.Structure): _fields_ = [("read_write", ctypes.c_uint8), ("command", ctypes.c_uint8), ("size", ctypes.c_uint32), ("data", ctypes.POINTER(data))]
bus, addr = int(sys.argv[1]), int(sys.argv[2], 16)
start = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0
end = int(sys.argv[4], 16) if len(sys.argv) > 4 else 0xff
fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)
fcntl.ioctl(fd, I2C_SLAVE_FORCE, addr)
for row in range(start & ~0xf, end + 1, 16):
    out = []
    for reg in range(row, row + 16):
        if reg < start or reg > end:
            out.append("  "); continue
        d = data()
        try:
            fcntl.ioctl(fd, I2C_SMBUS, args(1, reg, 2, ctypes.pointer(d))); out.append(f"{d.byte:02x}")
        except OSError:
            out.append("--")
    print(f"{row:02x}: " + " ".join(out))
