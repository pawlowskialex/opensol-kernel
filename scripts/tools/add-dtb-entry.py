#!/usr/bin/env python3
"""Insert `dtb-$(CONFIG_ARCH_MEDIATEK) += <name>.dtb` in sorted position.
  add-dtb-entry.py <Makefile> <name.dtb>"""
import sys
p, name = sys.argv[1:3]
lines = open(p).read().splitlines(keepends=True)
new = f"dtb-$(CONFIG_ARCH_MEDIATEK) += {name}\n"
if new in lines:
    sys.exit(0)
idx = [i for i, l in enumerate(lines) if l.startswith("dtb-$(CONFIG_ARCH_MEDIATEK) += ")]
pos = next((i for i in idx if lines[i].split("+= ")[1].strip() > name), idx[-1] + 1)
lines.insert(pos, new)
open(p, "w").write("".join(lines))
print(f"inserted at line {pos + 1}")
