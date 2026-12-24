#!/usr/bin/env python3
"""Read-only SMBus probe (no i2c-tools on the device). Run as root.

  i2c-probe.py BUS ADDR:REG[:w] [ADDR:REG[:w] ...]

Each spec is a byte read (or a word read with :w) of REG at ADDR, with the
address forced. NAKs print the errno instead of aborting.
"""
import ctypes, fcntl, os, sys
I2C_SLAVE_FORCE, I2C_SMBUS = 0x0706, 0x0720
class data(ctypes.Union): _fields_ = [("byte", ctypes.c_uint8), ("word", ctypes.c_uint16), ("block", ctypes.c_uint8 * 34)]
class args(ctypes.Structure): _fields_ = [("read_write", ctypes.c_uint8), ("command", ctypes.c_uint8), ("size", ctypes.c_uint32), ("data", ctypes.POINTER(data))]
bus = int(sys.argv[1])
fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)
for spec in sys.argv[2:]:
    p = spec.split(":"); addr, reg = int(p[0], 16), int(p[1], 16); word = len(p) > 2
    fcntl.ioctl(fd, I2C_SLAVE_FORCE, addr)
    d = data(); a = args(1, reg, 3 if word else 2, ctypes.pointer(d))
    try:
        fcntl.ioctl(fd, I2C_SMBUS, a)
        print(f"{addr:#04x} reg {reg:#04x} = {(d.word if word else d.byte):#x}")
    except OSError as e:
        print(f"{addr:#04x} reg {reg:#04x}: {e.strerror}")
