#!/usr/bin/env bash
# Host unit test for the dtbswap stub's copy_bootargs(): compiles the stub's
# own FDT helpers natively (extracted from main.c), copies a command line from
# a fake "LK" fdt into a padded DTB, and checks the result with fdtget.
#   stub-bootargs-test.sh <stub-main.c> <padded.dtb> '<LK command line>'
# Checks: swiotlb=noforce is gone (anywhere in the line), every other argument
# is kept in order, the stub's extra flags follow, the DTB still parses and
# nothing but /chosen/bootargs changed.
set -euo pipefail
src=$1 dtb=$2 lk=$3 t=$(mktemp -d)
{
  sed -n '/^typedef unsigned char u8;/,/^};/p' "$src"            # types + fdt_header
  grep -E '^#define FDT_' "$src"
  sed -n '/^static const char extra_args\[\] =/,/;$/p' "$src"
  grep '^static const char drop_arg\[\]' "$src"
  for f in be32 memcpy_ streq fdt_find is_drop_arg copy_bootargs; do
    awk -v f="$f" '
      $0 ~ "^static [a-z0-9_ *]*[ *]"f"\\(" {p=1}
      p {print} p && /^}/ {p=0; print ""}' "$src"
  done
  cat <<'C'
#include <stdio.h>
int main(int c, char **v) {
	static unsigned char a[1 << 20], b[1 << 20];
	FILE *f = fopen(v[1], "rb"); size_t n = fread(a, 1, sizeof(a), f); fclose(f);
	f = fopen(v[2], "rb"); fread(b, 1, sizeof(b), f); fclose(f);
	if (copy_bootargs(a, b)) { puts("copy_bootargs failed"); return 1; }
	f = fopen(v[3], "wb"); fwrite(a, 1, n, f); fclose(f);
	return 0;
}
C
} > "$t/t.c"
gcc -O1 -Wall -Wno-unused-function -o "$t/t" "$t/t.c"
cp "$dtb" "$t/lk.dtb"
fdtput -t s "$t/lk.dtb" /chosen bootargs "$lk"
"$t/t" "$dtb" "$t/lk.dtb" "$t/out.dtb"
# fdtget shows the NUL padding after the string as spaces: strip it
got=$(fdtget -t s "$t/out.dtb" /chosen bootargs | sed 's/ *$//')
extra=$(sed -n '/^static const char extra_args\[\] =/,/;$/p' "$src" | grep -o '"[^"]*"' | tr -d '"' | tr -d '\n')
want=$(printf '%s' "$lk" | python3 -c 'import sys; print(" ".join(a if a != "swiotlb=noforce" else "" for a in sys.stdin.read().split(" ")), end="")')
fail=0
printf '%s' "$got" | tr ' ' '\n' | grep -qx 'swiotlb=noforce' && { echo "FAIL: swiotlb=noforce still there"; fail=1; }
[ "$got" = "$want$extra" ] || { echo "FAIL: bootargs"; echo " got: [$got]"; echo "want: [$want$extra]"; fail=1; }
dtc -q -I dtb -O dts "$t/out.dtb" >/dev/null || { echo "FAIL: dtb no longer parses"; fail=1; }
cmp -s <(fdtput -t s "$t/out.dtb" /chosen bootargs x && dtc -q -I dtb -O dts "$t/out.dtb") \
       <(cp "$dtb" "$t/ref.dtb" && fdtput -t s "$t/ref.dtb" /chosen bootargs x && dtc -q -I dtb -O dts "$t/ref.dtb") \
  || { echo "FAIL: something besides bootargs changed"; fail=1; }
rm -rf "$t"
[ $fail = 0 ] && echo "PASS: [$got]"
exit $fail
