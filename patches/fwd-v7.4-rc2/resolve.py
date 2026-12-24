#!/usr/bin/env python3
"""Conflict resolutions for carrying community 40b46d6 onto v7.4-rc2.
Each entry: file -> list of per-hunk resolvers (ours=HEAD/mainline, theirs=community)."""
import re, subprocess, sys

def H(o, t): return o
def T(o, t): return t
def both(o, t): return o + t

R = {
 "arch/arm64/kernel/Makefile":   [lambda o, t: o.replace("jump_label.o", "jump_label.o jagar_fbcon.o")],
 # mainline no longer calls early_ioremap_reset(); keep only the (always-safe) pointer drops
 "arch/arm64/kernel/setup.c":    [lambda o, t: t.replace("\tearly_ioremap_reset();\n", "")],
 # keep the hardware-proven community DSI sequence
 "drivers/gpu/drm/mediatek/mtk_dsi.c": [T, T],
 "drivers/mailbox/mtk-cmdq-mailbox.c": [H],
 "drivers/usb/musb/mediatek.c":  [H],
 "drivers/pmdomain/mediatek/mtk-pm-domains.h": [lambda o, t: o + t.replace("BIT(13)", "BIT(15)")],
 "drivers/pmdomain/mediatek/mtk-pm-domains.c": [
     # keep community power-on delay; mainline relocated the RTFF PCIE_PHY handling
     lambda o, t: t.split("\tif (pd->data->rtff_type == SCPSYS_RTFF_TYPE_PCIE_PHY)")[0],
     # community power-off ordering, then mainline's remainder (ack wait + new simple pwrseq)
     lambda o, t: t + o.split("regmap_clear_bits(scpsys->base, pd->data->ctl_offs, PWR_ON_BIT);\n", 1)[1],
 ],
 "drivers/hid/hid-multitouch.c": [
     lambda o, t: o + t.replace("BIT(26)", "BIT(27)"),
     lambda o, t: o + t.replace("0x0117", "0x0118"),
 ],
 "init/main.c": [
     lambda o, t: o + "\tjagar_late_wdt_checkpoint(23);\n",
     lambda o, t: "\tjagar_late_wdt_checkpoint(20);\n" + o,
 ],
}

# Resolvers are written as fn(mainline_side, community_side). In a cherry-pick
# onto mainline HEAD is mainline; in `git merge v7.4-rc2` from jagar HEAD is the
# community, so pass --swap.
SWAP = "--swap" in sys.argv

pat = re.compile(r"^<<<<<<< [^\n]*\n(.*?)^=======\n(.*?)^>>>>>>> [^\n]*\n", re.S | re.M)
for f, fns in R.items():
    s = open(f).read()
    hunks = pat.findall(s)
    if len(hunks) != len(fns):
        sys.exit(f"{f}: expected {len(fns)} hunks, found {len(hunks)}")
    it = iter(fns)
    s = pat.sub(lambda m: next(it)(*((m.group(2), m.group(1)) if SWAP else (m.group(1), m.group(2)))), s)
    open(f, "w").write(s)
    subprocess.run(["git", "add", f], check=True)
    print(f"resolved {f} ({len(fns)} hunks)")

# Mainline grew its own alarm support; take its driver wholesale.
subprocess.run(["git", "checkout", "--theirs" if SWAP else "--ours", "--", "drivers/rtc/rtc-s35390a.c"], check=True)
subprocess.run(["git", "add", "drivers/rtc/rtc-s35390a.c"], check=True)
print("resolved drivers/rtc/rtc-s35390a.c (mainline version)")
left = subprocess.run(["git", "diff", "--name-only", "--diff-filter=U"], capture_output=True, text=True).stdout
if left.strip():
    sys.exit("still unresolved:\n" + left)
if subprocess.run(["git", "grep", "-nE", "^(<<<<<<<|>>>>>>>) "], capture_output=True).stdout:
    sys.exit("conflict markers remain")
