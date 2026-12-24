#!/usr/bin/env bash
# DEBUG ONLY (in the container): branch debug/vdec = opensol/m2-integration +
# one commit that marks the vdecsys gates CLK_IGNORE_UNUSED, so that
# clk_disable_unused() doesn't read vdecsys while the VDEC domain is off.
# Mainline's siblings (MT8186/8192/8195/8188) do that read on every boot; on
# MT6789 it is untested, and a hang there needs the owner at the device.
# NO LONGER NEEDED (2026-11-18): opensol93 booted without it; the read is
# safe on MT6789. Kept for reference.
# Prints the commit to build with `scripts/opensol kbuild`.
set -euo pipefail
wt=/work/wt/dbgvdec
[ -d "$wt" ] || git -C /work/linux worktree add -q --detach "$wt" opensol/m2-integration
cd "$wt"
git checkout -q -f -B debug/vdec opensol/m2-integration
git clean -qfd
python3 /opensol/patches/debug/vdec-dbg/clk-ignore-unused.py
git -c user.name=opensol -c user.email=opensol@localhost commit -qam \
    "DEBUG ONLY: keep vdecsys out of clk_disable_unused"
git rev-parse --short HEAD
