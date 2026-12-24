#!/usr/bin/env python3
"""Decode the debug dtbswap stub's persistent breadcrumb (docs/tracing.md).

  stub-trace.py stub-trace.bin [--image Image] [--dtb padded.dtb]

The stub (patches/community/dtbswap-persistent-trace.diff) writes this record
at 0x9fe60000 on every entry. With --image/--dtb the sums it measured are
compared with the same sums of the files that were packed:
  sum_src  the kernel as LK left it in DRAM (before the stub's copy)
  sum_dst  the kernel after the copy to 0x44000000
  sum_dtb  our dtb in the payload, before the stub patches it
"""
import argparse
import array
import struct

FMT = "<4I8Q4I"
NAMES = ("magic count step el sctlr vbar t_entry t_jump sum_src sum_dst sum_dtb "
         "lk_fdt kern_len dtb_len cntfrq done").split()


def sum32(b):
    n = len(b) & ~3
    w = array.array("I", b[:n])
    t = 0
    for i, x in enumerate(b[n:]):
        t |= x << (8 * i)
    return sum(w) + t


ap = argparse.ArgumentParser()
ap.add_argument("trace")
ap.add_argument("--image")
ap.add_argument("--dtb")
a = ap.parse_args()
r = dict(zip(NAMES, struct.unpack_from(FMT, open(a.trace, "rb").read())))
if r["magic"] != 0x4254534F:
    raise SystemExit("no OSTB record")
frq = r["cntfrq"] or 13000000
print("entry #%d  step %#x  done %s  EL%d  SCTLR %#x (M=%d C=%d I=%d)  VBAR %#x" % (
    r["count"], r["step"], "yes" if r["done"] == 0xD0E else "NO", r["el"], r["sctlr"],
    r["sctlr"] & 1, (r["sctlr"] >> 2) & 1, (r["sctlr"] >> 12) & 1, r["vbar"]))
print("t_entry %.3f s since counter start; stub took %s" % (
    r["t_entry"] / frq, "%.3f s" % ((r["t_jump"] - r["t_entry"]) / frq) if r["t_jump"] else "-"))
print("lk_fdt %#x  kern_len %d  dtb_len %d" % (r["lk_fdt"], r["kern_len"], r["dtb_len"]))
exp = {}
if a.image:
    img = open(a.image, "rb").read()
    exp["sum_src"] = exp["sum_dst"] = sum32(img)
    if len(img) != r["kern_len"]:
        print("NOTE: kern_len differs from --image size %d" % len(img))
if a.dtb:
    exp["sum_dtb"] = sum32(open(a.dtb, "rb").read())
for k in ("sum_src", "sum_dst", "sum_dtb"):
    v = r[k]
    tag = ""
    if k in exp:
        tag = "OK" if v == exp[k] else "MISMATCH (expected %#x)" % exp[k]
    print("%-8s %#018x %s" % (k, v, tag))
