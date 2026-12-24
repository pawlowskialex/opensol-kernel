#!/usr/bin/env python3
"""Build series 18 (ELAN MN29005 ambient light sensor) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces:

  1. dt-bindings: iio: light: Add ELAN MN29005
  2. iio: light: Add ELAN MN29005 ambient light sensor driver

There is no public datasheet. The register layout and the three gain /
integration-time presets come from MediaTek's GPL driver for the part
(drivers/misc/mediatek/sensor/2.0/mn29005/ in OnePlus's mt6893 kernel,
commit 48f1797695e2); the stock DC-1 runs the same code on its SCP
(mn29xxx strings in scp.img). Written from that source, not from the
community driver. See patches/18-mn29005/README.md.
"""
import shutil
import subprocess
import sys

sys.path.insert(0, "/opensol/patches")
from maintainers import add_entry  # noqa: E402

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
F = "/opensol/patches/files/light/"
BD = "Documentation/devicetree/bindings/iio/light/"
D = "drivers/iio/light/"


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


shutil.copy(F + "elan,mn29005.yaml", BD)
commit("dt-bindings: iio: light: Add ELAN MN29005",
       "The MN29005 is an I2C ambient light and proximity sensor with an\n"
       "interrupt output.")

shutil.copy(F + "mn29005.c", D)
edit(D + "Kconfig", "config NOA1305\n", """config MN29005
	tristate "ELAN MN29005 ambient light sensor"
	depends on I2C
	select REGMAP_I2C
	help
	  Say Y here if you want to build support for the ambient light
	  sensor of the ELAN MN29005.

	  To compile this driver as a module, choose M here: the module will
	  be called mn29005.

config NOA1305
""")
edit(D + "Makefile", "obj-$(CONFIG_NOA1305)\t\t+= noa1305.o\n",
     "obj-$(CONFIG_MN29005)\t\t+= mn29005.o\nobj-$(CONFIG_NOA1305)\t\t+= noa1305.o\n")
commit("iio: light: Add ELAN MN29005 ambient light sensor driver",
       "Add a driver for the ambient light sensor of the ELAN MN29005. The\n"
       "chip is idle between reads: each read runs one conversion. The\n"
       "driver steps between three gain and integration time presets until\n"
       "the result is in range, and reports counts in units of the most\n"
       "sensitive preset. The proximity sensor is not supported.\n\n"
       "There is no public datasheet; the register layout and presets follow\n"
       "MediaTek's GPL driver for the part.")

# ------------------------------------------------------------ MAINTAINERS
add_entry("ELAN MN29005 AMBIENT LIGHT SENSOR DRIVER", [
    "M:\tAlex Pawlowski <pawlowski.alx@gmail.com>",
    "L:\tlinux-iio@vger.kernel.org",
    "S:\tMaintained",
    "F:\tDocumentation/devicetree/bindings/iio/light/elan,mn29005.yaml",
    "F:\tdrivers/iio/light/mn29005.c",
])
commit("MAINTAINERS: Add an entry for the ELAN MN29005 light sensor driver",
       "Add myself as the maintainer of the new MN29005 driver and its binding.")
