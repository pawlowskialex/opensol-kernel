#!/usr/bin/env bash
# DEBUG ONLY overlay for hardware bring-up: community jagar_fbcon (printk drawn
# straight into LK's scanout from setup_arch onward) + initcall_debug default on.
#   add-debug-console.sh <base-branch> <new-branch>
set -euo pipefail
cd /work/linux
git checkout -q -f -B "$2" "$1"
git show fwd/v7.4-rc2:arch/arm64/kernel/jagar_fbcon.c > arch/arm64/kernel/jagar_fbcon.c
sed -i 's/^\(\t\t\t   jump_label.o\)$/\1 jagar_fbcon.o/' arch/arm64/kernel/Makefile
grep -q jagar_fbcon.o arch/arm64/kernel/Makefile
python3 - <<'PY'
p = "arch/arm64/kernel/setup.c"; s = open(p).read()
a = "\tpaging_init();\n"
assert s.count(a) == 1
s = s.replace(a, a + "\n\t/* DEBUG ONLY: LK scanout reachable via __va() from here */\n\tjagar_fbcon_early_init();\n")
s = s.replace("static int __init topology_init(void)", "void jagar_fbcon_early_init(void);\n\nstatic int __init topology_init(void)", 1) \
    if "void jagar_fbcon_early_init(void);" not in s else s
open(p, "w").write(s)
PY
grep -q "^void jagar_fbcon_early_init(void);" arch/arm64/kernel/setup.c || sed -i '0,/^#include <asm\/setup.h>/s//#include <asm\/setup.h>\nvoid jagar_fbcon_early_init(void);/' arch/arm64/kernel/setup.c
sed -i 's/^bool initcall_debug;/bool initcall_debug = true;/' init/main.c
git -c user.name=b -c user.email=b@x commit -qam "DEBUG ONLY: jagar_fbcon panel console + initcall_debug" && git add -A && git -c user.name=b -c user.email=b@x commit -q --amend --no-edit
git log --oneline -1; git diff --stat HEAD~1 | tail -1
