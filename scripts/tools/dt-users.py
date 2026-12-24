#!/usr/bin/env python3
"""List DT nodes that carry a property, with their enabled/disabled status.
  dt-users.py <file.dts> <property>"""
import re
import sys

dts, prop = open(sys.argv[1]).read(), sys.argv[2]
for m in re.finditer(r"\n\t*([\w@,.-]+) \{([^{}]*)", dts):
    body = m.group(2)
    v = re.search(re.escape(prop) + r" = <([^>]*)>", body)
    if v:
        st = "disabled" if 'status = "disabled"' in body else "ENABLED"
        print(f"{st:9s} {m.group(1)}: {v.group(1)}")
