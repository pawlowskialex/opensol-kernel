#!/usr/bin/env python3
"""DEBUG ONLY (cwd: kernel tree): mark the MT6789 vdecsys gates
CLK_IGNORE_UNUSED. Used by make-test-branch.sh."""
p = "drivers/clk/mediatek/clk-mt6789-vdec.c"
s = open(p).read()
anchor = "\t\t.ops = &mtk_clk_gate_ops_"
assert s.count(anchor) == 4, "gate macro anchors"
s = s.replace(anchor, "\t\t.flags = CLK_IGNORE_UNUSED,\t\\\n" + anchor)
open(p, "w").write(s)
