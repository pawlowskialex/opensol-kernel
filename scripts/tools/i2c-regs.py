#!/usr/bin/env python3
"""Read I2C registers with SMBus byte reads (no i2c-tools on the device).

  i2c-regs.py BUS ADDR-HEX REG-HEX [REG-HEX...]   (run as root; forces the address)
"""
import ctypes, fcntl, os, sys
I2C_SLAVE_FORCE, I2C_SMBUS = 0x0706, 0x0720
class data(ctypes.Union): _fields_ = [("byte", ctypes.c_uint8), ("word", ctypes.c_uint16), ("block", ctypes.c_uint8 * 34)]
class args(ctypes.Structure): _fields_ = [("read_write", ctypes.c_uint8), ("command", ctypes.c_uint8), ("size", ctypes.c_uint32), ("data", ctypes.POINTER(data))]
bus, addr = int(sys.argv[1]), int(sys.argv[2], 16)
fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)
fcntl.ioctl(fd, I2C_SLAVE_FORCE, addr)
for reg in [int(r, 16) for r in sys.argv[3:]]:
    d = data(); a = args(1, reg, 2, ctypes.pointer(d))  # I2C_SMBUS_READ, BYTE_DATA
    fcntl.ioctl(fd, I2C_SMBUS, a)
    print("reg %#04x = %#04x" % (reg, d.byte))
