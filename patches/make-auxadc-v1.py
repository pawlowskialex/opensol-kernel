#!/usr/bin/env python3
"""Build series 24 (MT6358 AUXADC battery-voltage fixes) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces two commits,
both fixes for mainline's mt6359-auxadc (found on the DC-1's MT6366, an
MT6358 variant, 2026-11-14; docs/power.md "PMIC AUXADC"):

  1. iio: adc: mt6359: Mask the ready bit in MT6357/MT6358 impedance readings
  2. iio: adc: mt6359: Fix the MT6358 battery voltage scale

On the DC-1, `batt_v` read raw 59164 = 0x8000 | 26396 (ready bit set), and
26396 equals the BATADC reading taken at the same time (26395), which the
driver scales by 3/1 to the correct 4.35 V; VBAT's 7/2 (MT6359's ratio)
would give 5.07 V. Both still in torvalds/master as of v7.4-rc3.
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
F = "drivers/iio/adc/mt6359-auxadc.c"
FIXES = 'Fixes: 3587914bf61d ("iio: adc: Add support for MediaTek MT6357/8/9 Auxiliary ADC")'


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body):
    msg = f"{subject}\n\n{body}\n\n{FIXES}\nSigned-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


edit(F, """	if (vbat)
		*vbat = val_v;
	if (ibat)
		*ibat = 0;
""", """	if (vbat)
		*vbat = val_v & GENMASK(chan->scan_type.realbits - 1, 0);
	if (ibat)
		*ibat = 0;
""")
commit("iio: adc: mt6359: Mask the ready bit in MT6357/MT6358 impedance readings",
       "The MT6357/MT6358 battery impedance result is read from an AUXADC data\n"
       "register whose bit 15 is the ready flag, as for every other channel.\n"
       "mt6359_auxadc_read_adc() masks the reading to the channel's resolution,\n"
       "but mt6358_read_imp() returns the register as is, so a 15-bit batt_v\n"
       "reading comes back with 32768 added.\n\n"
       "Mask it the same way. On an MT6366 (MT6358 family) the raw value goes\n"
       "from 59164 to 26396, which matches the BATADC reading of the same\n"
       "battery taken at the same time (26395).")

edit(F, "	MTK_PMIC_ADC_CHAN(VBAT, 0, 0, PMIC_AUXADC_IMP0, 8, 128, 7, 2),\n",
        "	MTK_PMIC_ADC_CHAN(VBAT, 0, 0, PMIC_AUXADC_IMP0, 8, 128, 3, 1),\n")
commit("iio: adc: mt6359: Fix the MT6358 battery voltage scale",
       "The MT6358 VBAT impedance channel uses MT6359's 7/2 divider ratio, but\n"
       "on MT6358 the battery voltage is measured through the same 3/1 divider\n"
       "as BATADC, which the driver already scales by 3/1 (as it does both\n"
       "channels on MT6357). On an MT6366 (MT6358 family) the two channels\n"
       "return the same raw value for the same battery: 26396 vs 26395, i.e.\n"
       "4.35 V with 3/1, as the battery's fuel gauge reports, but 5.07 V with\n"
       "7/2.\n\n"
       "Use 3/1 for VBAT on MT6358.")
