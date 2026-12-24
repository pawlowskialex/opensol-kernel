#!/usr/bin/env python3
"""One-shot readings of the MT6375 charger ADC over i2c-dev (run as root).

Writes only the ADC one-shot trigger (0x1A6), and ADCEN (0x1A4 bit 7) if it
is off. Register map and scales from MediaTek's vendor mt6375-adc.c; see
docs/power.md "Charger ADC".
"""
import ctypes, fcntl, os, sys, time
I2C_SLAVE_FORCE, I2C_SMBUS = 0x0706, 0x0720
class data(ctypes.Union): _fields_ = [("byte", ctypes.c_uint8), ("word", ctypes.c_uint16), ("block", ctypes.c_uint8 * 34)]
class args(ctypes.Structure): _fields_ = [("read_write", ctypes.c_uint8), ("command", ctypes.c_uint8), ("size", ctypes.c_uint32), ("data", ctypes.POINTER(data))]
fd = os.open("/dev/i2c-5", os.O_RDWR); fcntl.ioctl(fd, I2C_SLAVE_FORCE, 0x34)
def rd(r):
    d = data(); fcntl.ioctl(fd, I2C_SMBUS, args(1, r, 2, ctypes.pointer(d))); return d.byte
def wr(r, v):
    d = data(); d.byte = v; fcntl.ioctl(fd, I2C_SMBUS, args(0, r, 2, ctypes.pointer(d)))
CH = {1: ("CHGVIN (VBUS)", 6.25, "mV"), 3: ("VSYS", 1.25, "mV"), 4: ("VBAT", 1.25, "mV"),
      5: ("IBUS", 2.5, "mA"), 6: ("IBAT", 2.5, "mA"), 8: ("TEMP_JC", None, "C"),
      9: ("VREFTS", 1.25, "mV"), 10: ("TS", 1.25, "mV")}
cfg1 = rd(0xa4); print(f"CFG1={cfg1:#04x} CHEN={rd(0xa7):#04x}{rd(0xa8):02x}")
if not cfg1 & 0x80:
    wr(0xa4, cfg1 | 0x80); print("ADC enabled")
for ch, (name, scale, unit) in CH.items():
    wr(0xa6, ch << 4); time.sleep(0.006)
    for _ in range(20):
        if not rd(0xa6) & 0xf0: break
        time.sleep(0.001)
    reg = 0xaa + (ch - 1) * 2
    raw = rd(reg) << 8 | rd(reg + 1)
    val = raw - 56 if scale is None else raw * scale
    print(f"{name:14s} raw={raw:5d}  {val:8.1f} {unit}")
