#!/usr/bin/env python3
"""Build series 07 (DC-1 input devices) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces:

  1. dt-bindings: input: touchscreen: trivial-touch: Add ILI2910
  2. Input: ilitek_ts_i2c - Add ILI2910 compatible
  3. dt-bindings: input: hid-over-i2c: Document the reset GPIO

The pen digitizer (i2c9 @0x09) is HID-over-I2C: it serves a valid HID
descriptor at register 0x0001 (vendor 0x2d1f, product 0x0199, version 0x0252,
530-byte report descriptor), read on the DC-1 on 2026-11-12. So mainline
i2c-hid drives it and the community's wacom_i2c rework is not needed; the
binding only lacks the reset GPIO and its delay, which i2c-hid-of already
implements.

The DC-1's touch controller identifies itself as ILI2910 with protocol 0x600
(read by the driver on the community kernel, 2026-11-12) and works with the
unmodified protocol code. The community's vendor reset sequence and
"tchip,ilitek" compatible are not carried; its supply is a GPIO-switched
fixed regulator that the board keeps on.
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
TT = "Documentation/devicetree/bindings/input/touchscreen/trivial-touch.yaml"
IL = "drivers/input/touchscreen/ilitek_ts_i2c.c"
HO = "Documentation/devicetree/bindings/input/hid-over-i2c.yaml"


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


edit(TT, "      - ilitek,ili2521\n", "      - ilitek,ili2521\n      - ilitek,ili2910\n")
commit("dt-bindings: input: touchscreen: trivial-touch: Add ILI2910",
       "Add the Ilitek ILI2910, a 10-point capacitive touch controller that\n"
       "speaks the same I2C protocol as the ILI2130 and ILI2520 parts.")

edit(IL, '\t{.compatible = "ilitek,ili2521",},\n',
     '\t{.compatible = "ilitek,ili2521",},\n\t{.compatible = "ilitek,ili2910",},\n')
commit("Input: ilitek_ts_i2c - Add ILI2910 compatible",
       "The ILI2910 reports protocol version 0x600 and works with the existing\n"
       "protocol handling. Tested on a Daylight DC-1.")

edit(HO, """  post-power-on-delay-ms:
    description: Time required by the device after enabling its regulators
      or powering it on, before it is ready for communication.
""", """  post-power-on-delay-ms:
    description: Time required by the device after enabling its regulators
      or powering it on, before it is ready for communication.

  post-reset-deassert-delay-ms:
    description: Time required by the device after its reset has been
      deasserted, before it is ready for communication.

  reset-gpios:
    maxItems: 1
""")
edit(HO, """required:
  - compatible
  - reg
  - interrupts
""", """required:
  - compatible
  - reg
  - interrupts

dependencies:
  post-reset-deassert-delay-ms: [ reset-gpios ]
""")
commit("dt-bindings: input: hid-over-i2c: Document the reset GPIO",
       "i2c-hid-of has handled a reset GPIO and a delay after releasing it for\n"
       "a long time, but the binding never described them, so boards that need\n"
       "to release a reset line cannot pass dtbs_check. The driver reads the\n"
       "delay as post-reset-deassert-delay-ms and says of it: \"this MUST not\n"
       "be used in devicetree files without first adding it to the DT\n"
       "bindings\". Document both, the delay only together with the GPIO.\n\n"
       "Chip-specific bindings with the timing in a driver (as for\n"
       "elan,ekth6915) don't fit here: the pen controller on the Daylight\n"
       "DC-1 reports only a generic HID descriptor, and nothing names its\n"
       "chip.")
