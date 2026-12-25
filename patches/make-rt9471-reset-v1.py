#!/usr/bin/env python3
"""Build series 29 (wait after the RT9471's register reset) on top of v7.4.

Run inside a clean kernel worktree at v7.4 (cwd). Produces one commit,
independent of series 15.
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
RD = "drivers/power/supply/rt9471.c"

s = open(RD).read()
old = "\tREG_SEQ0(RT9471_REG_INFO, 0x80), /* REG_RST */\n"
if s.count(old) != 1:
    sys.exit(f"{RD}: anchor not found")
s = s.replace(old, """\t/* REG_RST, the chip can miss accesses for a moment after it */
\tREG_SEQ(RT9471_REG_INFO, 0x80, 10000),
""")
open(RD, "w").write(s)
msg = f"""power: supply: rt9471: Wait after the register reset

The probe resets the registers and goes on with the next register write
right away. On the Daylight DC-1 tablet that write fails in about one boot
out of four, and the charger is then not set up:

  rt9471 7-0053: error -110: Failed to init registers

or the same with -6. A trace of the bus shows that it is always the first
write after the reset that fails, either not acknowledged or without an
end, while the accesses before it, the reset included, are fine. No other
device uses the bus at that time. Binding the driver again later works.

Wait 10 ms after the reset. The datasheet is not public, so the time is
an estimate with a margin, not a documented value.

Fixes: 4a1a5f6781d8 ("power: supply: rt9471: Add Richtek RT9471 charger driver")
Cc: stable@vger.kernel.org
Signed-off-by: {ME}
"""
subprocess.run(["git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
                "commit", "-q", "-a", "-m", msg], check=True)
