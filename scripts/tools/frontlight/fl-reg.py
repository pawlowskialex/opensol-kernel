#!/usr/bin/env python3
"""Root helper for frontlight-test.py: brightness and RT4539 registers.

  fl-reg.py set white|amber VALUE        sysfs brightness (0-4095)
  fl-reg.py get white|amber REG          read a register (hex)
  fl-reg.py reg white|amber REG VALUE    write a register (hex), driver bound

Registers the driver never writes (0x00 dimming mode, 0x06 filter/slope/
fade, 0x09 PFM) can be changed under it; the chip resets them whenever the
driver pulls EN low (brightness 0), so the UI writes them again after that.
"""
import ctypes
import fcntl
import os
import sys

BUS = {"white": 5, "amber": 2}
ADDR = 0x3C
I2C_SLAVE_FORCE, I2C_SMBUS = 0x0706, 0x0720


class Data(ctypes.Union):
    _fields_ = [("byte", ctypes.c_uint8), ("word", ctypes.c_uint16), ("block", ctypes.c_uint8 * 34)]


class Args(ctypes.Structure):
    _fields_ = [("read_write", ctypes.c_uint8), ("command", ctypes.c_uint8),
                ("size", ctypes.c_uint32), ("data", ctypes.POINTER(Data))]


def smbus(fd, rw, reg, val=0):  # SMBus byte-data transfer (rw 1 = read)
    d = Data()
    d.byte = val
    fcntl.ioctl(fd, I2C_SMBUS, Args(rw, reg, 2, ctypes.pointer(d)))
    return d.byte


def dev(light):
    fd = os.open("/dev/i2c-%d" % BUS[light], os.O_RDWR)
    fcntl.ioctl(fd, I2C_SLAVE_FORCE, ADDR)
    return fd


cmd, light = sys.argv[1], sys.argv[2]
if cmd == "set":
    with open("/sys/class/backlight/frontlight-%s/brightness" % light, "w") as f:
        f.write(str(int(sys.argv[3])))
elif cmd == "get":
    print("%#04x" % smbus(dev(light), 1, int(sys.argv[3], 16)))
elif cmd == "reg":
    smbus(dev(light), 0, int(sys.argv[3], 16), int(sys.argv[4], 16))
else:
    sys.exit(__doc__)
