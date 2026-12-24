#!/usr/bin/env python3
"""Build series 09 (Richtek RT4539 backlight) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces:

  1. dt-bindings: leds: backlight: Add Richtek RT4539
  2. backlight: Add Richtek RT4539 driver

Written from Richtek's public datasheet DS4539-01 (Aug 2022), not from the
community driver: the DC-1 community's rt4539.c (908 lines) pairs two chips
into one device with a "warmth" attribute, fades, brightness profiles and
raw register values in DT. This driver registers one plain backlight device
per chip and programs only what the datasheet says is needed for I2C
brightness control:

  0x02 ILED current        from led-max-microamp (10.04 + 0.12 mA steps)
  0x03 [2:0] resolution    12 bit (reset default, written to be sure)
  0x07 [1:0] source        01 = I2C brightness registers (reset: PWM pin)
  0x0b [6:1] FBn_EN        from led-sources; [7] BL_EN last
  0x04/0x05 brightness     written back to back (latched on the LSB)

0xff (MTP programming) is outside the regmap. Board stock values of the
slope (0x06), soft start (0x08) and PFM (0x09) registers are left at reset
defaults; see patches/09-rt4539/README.md.
"""
import shutil
import subprocess
import sys

sys.path.insert(0, "/opensol/patches")
from maintainers import add_entry  # noqa: E402

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
F = "/opensol/patches/files/backlight/"
BD = "Documentation/devicetree/bindings/leds/backlight/"
D = "drivers/video/backlight/"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body):
    msg = f"{subject}\n\n{body}\n\nSigned-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


shutil.copy(F + "richtek,rt4539.yaml", BD)
commit("dt-bindings: leds: backlight: Add Richtek RT4539",
       "The RT4539 is a boost converter with six current sinks for white LED\n"
       "strings, controlled over I2C with 12-bit brightness.")

shutil.copy(F + "rt4539.c", D)
edit(D + "Kconfig", "config BACKLIGHT_SAHARA\n", """config BACKLIGHT_RT4539
	tristate "Richtek RT4539 Backlight Driver"
	depends on I2C
	select REGMAP_I2C
	help
	  Say Y to enable the backlight driver for the Richtek RT4539, a
	  6-channel WLED driver with I2C brightness control.

	  To compile this driver as a module, choose M here: the module will
	  be called rt4539.

config BACKLIGHT_SAHARA
""")
edit(D + "Makefile", "obj-$(CONFIG_BACKLIGHT_SAHARA)\t\t+= kb3886_bl.o\n",
     "obj-$(CONFIG_BACKLIGHT_RT4539)\t\t+= rt4539.o\nobj-$(CONFIG_BACKLIGHT_SAHARA)\t\t+= kb3886_bl.o\n")
commit("backlight: Add Richtek RT4539 driver",
       "Add a driver for the Richtek RT4539, a boost converter with six current\n"
       "sinks for white LED strings. Brightness is 12-bit and set over I2C;\n"
       "the chip is powered down through its EN pin while the brightness is 0.\n\n"
       "The Daylight DC-1 uses two of them, one for white and one for amber\n"
       "front light LEDs.")

# ------------------------------------------------------------ MAINTAINERS
add_entry("RICHTEK RT4539 BACKLIGHT DRIVER", [
    "M:\tAlex Pawlowski <pawlowski.alx@gmail.com>",
    "L:\tdri-devel@lists.freedesktop.org",
    "S:\tMaintained",
    "F:\tDocumentation/devicetree/bindings/leds/backlight/richtek,rt4539.yaml",
    "F:\tdrivers/video/backlight/rt4539.c",
])
commit("MAINTAINERS: Add an entry for the Richtek RT4539 backlight driver",
       "Add myself as the maintainer of the new RT4539 driver and its binding.")
