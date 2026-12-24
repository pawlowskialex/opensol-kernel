#!/usr/bin/env python3
"""Print whole DTS source nodes by label or node name.
  dts-node.py <file.dts[i]> <label-or-name>..."""
import re
import sys

src = open(sys.argv[1]).read()
for want in sys.argv[2:]:
    pat = re.compile(r"^([ \t]*)(?:(?:[\w-]+): )*(?:" + re.escape(want) + r"(?:@[0-9a-fA-F_x]+)?|[\w,.+-]+@?[\w,]*)\s*\{", re.M)
    found = False
    for m in re.finditer(r"^[ \t]*((?:[\w-]+:\s*)*)(&?[\w,.+@-]+)\s*\{", src, re.M):
        labels = [x.strip().rstrip(":") for x in m.group(1).split() if x.strip()]
        name = m.group(2)
        if want in labels or name == want or name.split("@")[0] == want or name == "&" + want:
            i, depth = m.end(), 1
            while depth:
                depth += {"{": 1, "}": -1}.get(src[i], 0)
                i += 1
            print(src[m.start():i + 1])
            found = True
    if not found:
        print(f"/* {want}: not found */")
