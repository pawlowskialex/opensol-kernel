#!/usr/bin/env python3
"""MT6789 clock-ID header vs driver consistency, and renumbering.

  clkids.py check   <kernel-tree>
  clkids.py renumber <kernel-tree> <map.json> <BLOCK[,BLOCK]>   e.g. TOP

The MediaTek helpers size each provider's clk_hw_onecell_data by the NUMBER of
clocks the driver registers, so every ID in the header must be < that count,
i.e. IDs must be dense per provider. `renumber` drops IDs the driver never
registers, renumbers each block densely in the original order, rewrites the
header in place, and writes {old_name: [old, new]} to map.json.
"""
import glob
import json
import re
import sys

HDR = "include/dt-bindings/clock/mediatek,mt6789-clk.h"


def load(tree):
    hdr = open(f"{tree}/{HDR}").read()
    src = "".join(open(f).read() for f in glob.glob(f"{tree}/drivers/clk/mediatek/clk-mt6789-*.c"))
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    used = set(re.findall(r"\b(CLK_[A-Z0-9_]+)\b", src))
    defs = re.findall(r"^#define\s+(CLK_[A-Z0-9_]+)\s+(\d+)\s*$", hdr, re.M)
    return hdr, used, defs


def block(name):
    # CLK_TOP_x, CLK_IFRAO_x, CLK_APMIXED_x, CLK_IMP_IIC_WRAP_C_x, CLK_CAM_x ...
    m = re.match(r"CLK_(IMP_IIC_WRAP_[A-Z]+|[A-Z0-9]+)_", name)
    return m.group(1)


def check(tree):
    _, used, defs = load(tree)
    blocks = {}
    for n, v in defs:
        if n.endswith("NR_CLK"):
            continue
        blocks.setdefault(block(n), []).append((int(v), n, n in used))
    bad = 0
    for b, ids in sorted(blocks.items()):
        ids.sort()
        reg = sum(1 for x in ids if x[2])
        mx = ids[-1][0]
        unreg = [x[1] for x in ids if not x[2]]
        ok = mx < reg and not unreg
        bad += not ok
        print(f"{b:18s} ids={len(ids):3d} max={mx:3d} registered={reg:3d} "
              f"{'ok' if ok else 'BROKEN'}{'  unregistered=' + ','.join(unreg[:5]) + ('...' if len(unreg) > 5 else '') if unreg else ''}")
    return bad


def renumber(tree, mapfile, only):
    hdr, used, defs = load(tree)
    counters, mapping, out = {}, {}, []
    for line in hdr.splitlines(keepends=True):
        m = re.match(r"^#define\s+(CLK_[A-Z0-9_]+)\s+(\d+)\s*$", line)
        if not m or m.group(1).endswith("NR_CLK") or block(m.group(1)) not in only:
            out.append(line)
            continue
        name, old = m.group(1), int(m.group(2))
        if name not in used:
            mapping[name] = [old, None]
            continue
        b = block(name)
        new = counters.get(b, 0)
        counters[b] = new + 1
        mapping[name] = [old, new]
        pad = "\t" * max(1, (40 - len(f"#define {name}")) // 8 + 1)
        out.append(f"#define {name}{pad}{new}\n")
    text = re.sub(r"\n{3,}", "\n\n", "".join(out))
    open(f"{tree}/{HDR}", "w").write(text)
    json.dump(mapping, open(mapfile, "w"), indent=0)
    dropped = sum(1 for v in mapping.values() if v[1] is None)
    moved = sum(1 for v in mapping.values() if v[1] is not None and v[0] != v[1])
    print(f"renumbered: dropped {dropped} unregistered ids, {moved} ids changed value")


if __name__ == "__main__":
    cmd, tree = sys.argv[1], sys.argv[2]
    if cmd == "check":
        sys.exit(1 if check(tree) else 0)
    renumber(tree, sys.argv[3], set(sys.argv[4].split(",")))
