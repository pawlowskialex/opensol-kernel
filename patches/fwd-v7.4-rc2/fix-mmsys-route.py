#!/usr/bin/env python3
"""v7.4 split MMSYS_ROUTE(from, to, ...) into MMSYS_ROUTE(from, fsid, to, tsid, ...)."""
import re, sys
p = sys.argv[1]
s = open(p).read()
def split(name):
    m = re.fullmatch(r"([A-Z][A-Z0-9_]*?)(\d*)", name.strip())
    return m.group(1), m.group(2)
def rep(m):
    (fb, fi), (tb, ti) = split(m.group(1)), split(m.group(2))
    return f"MMSYS_ROUTE({fb}, {fi}, {tb}, {ti},"
s2, n = re.subn(r"MMSYS_ROUTE\(\s*([A-Z][A-Z0-9_]*)\s*,\s*([A-Z][A-Z0-9_]*)\s*,", rep, s)
open(p, "w").write(s2)
print(f"{p}: rewrote {n} routes")
