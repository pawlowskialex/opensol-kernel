#!/usr/bin/env python3
"""Export series 12 (MT6789 display) as per-subsystem series.

Run in /work/wt/dts after m2-integration.sh. Kernel commits come from
opensol/02-mt6789-clk..opensol/12-mt6789-display, the DT commits from the
integration branch; each commit is assigned to a sub-series by its subject
(first match wins) and exported with git format-patch, numbered within its
sub-series in branch order. Unassigned commits abort the export.
"""
import os
import re
import subprocess
import sys

OUT = "/work/out/patches"
INTEGRATION = "opensol/m2-integration"

# (directory, [subject regexes]) in send order
SERIES = [
    ("12a-mt6789-mmsys-clk", [
        r"^dt-bindings: arm: mediatek: mmsys: Add MT6789$",
        r"^clk: mediatek: Add MT6789 mmsys clock controller$",
    ]),
    ("12b-mt6789-mmsys-mutex", [
        r"^soc: mediatek: mmsys: ",
        r"^dt-bindings: soc: mediatek: mutex: ",
        r"^soc: mediatek: mutex: ",
    ]),
    ("12c-mt6789-mipi-tx", [
        r"^dt-bindings: phy: mediatek,dsi-phy: ",
        r"^phy: mediatek: mipi-dsi: ",
    ]),
    ("12d-mt6789-drm", [
        r"^dt-bindings: display: mediatek: ",
        r"^drm/mediatek: ",
    ]),
    ("12e-dc1-panel", [
        r"^dt-bindings: display: panel: novatek,nt36523: ",
        r"^drm/panel: novatek-nt36523: ",
    ]),
    ("12f-mt6789-display-dts", [
        r"^arm64: dts: mediatek: mt6789: Add display power domain, mmsys and DSI$",
        r"^arm64: dts: mediatek: mt8781-daylight-dc1: Describe the display panel$",
        r"^arm64: dts: mediatek: mt8781-daylight-dc1: Keep the boot display powered$",
        r"^arm64: dts: mediatek: mt6789: Add the display pipeline$",
        r"^arm64: dts: mediatek: mt8781-daylight-dc1: Enable the display$",
        r"^arm64: dts: mediatek: mt8781-daylight-dc1: Keep the boot splash mapped$",
    ]),
]


def git(*a):
    return subprocess.run(["git", *a], check=True, capture_output=True, text=True).stdout


def commits(rng, *paths):
    out = git("log", "--reverse", "--format=%H %s", rng, "--", *paths)
    return [l.split(" ", 1) for l in out.splitlines()]


kernel = commits("opensol/02-mt6789-clk..opensol/12-mt6789-display")
dc1 = git("log", "--format=%H", "--grep=^arm64: dts: mediatek: Add Daylight DC-1$", "-1",
          INTEGRATION).strip()
dts = [c for c in commits(f"{dc1}..{INTEGRATION}", "arch/arm64/boot/dts")
       if any(re.search(p, c[1]) for p in SERIES[-1][1])]

assigned = {name: [] for name, _ in SERIES}
for sha, subj in kernel + dts:
    for name, pats in SERIES:
        if any(re.search(p, subj) for p in pats):
            assigned[name].append(sha)
            break
    else:
        sys.exit(f"unassigned commit: {subj}")

for name, shas in assigned.items():
    d = os.path.join(OUT, name)
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        os.remove(os.path.join(d, f))
    for n, sha in enumerate(shas, 1):
        git("format-patch", "-q", "-N", "--start-number", str(n), "-o", d, "-1", sha)
    print(f"{name}: {len(shas)} patches")
