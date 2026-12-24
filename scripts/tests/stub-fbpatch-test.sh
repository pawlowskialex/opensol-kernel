#!/usr/bin/env bash
# Host unit test for the dtbswap live-framebuffer patch: compiles the stub's
# own FDT helpers natively (extracted from main.c), runs patch_framebuffer()
# on a real DTB for each simulated scanout, and checks the result with fdtget.
#   stub-fbpatch-test.sh <stub-main.c> <padded.dtb>
set -euo pipefail
src=$1 dtb=$2 t=$(mktemp -d)
{
  sed -n '/^typedef unsigned char u8;/,/^};/p' "$src"            # types + fdt_header
  grep -E '^#define (FDT_|FB_PA|FB_STRIDE|FB_W|FB_H|FB_RES_SIZE)' "$src"
  echo 'static unsigned long fb_base; static u32 fb_pitch;'
  for f in be32 streq fdt_find2 put_be32 patch_framebuffer; do
    awk -v f="$f" '
      $0 ~ "^static [a-z0-9_ *]*[ *]"f"\\(" {p=1}
      p {print} p && /^}/ {p=0; print ""}' "$src"
  done
  cat <<'C'
#include <stdio.h>
#include <stdlib.h>
int main(int c, char **v) {
	FILE *f = fopen(v[1], "rb"); static unsigned char buf[1 << 20];
	size_t n = fread(buf, 1, sizeof(buf), f); fclose(f);
	fb_base = strtoul(v[3], 0, 0); fb_pitch = strtoul(v[4], 0, 0);
	patch_framebuffer(buf);
	f = fopen(v[2], "wb"); fwrite(buf, 1, n, f); fclose(f);
	return 0;
}
C
} > "$t/t.c"
gcc -O1 -Wall -Wno-unused-function -o "$t/t" "$t/t.c"
fail=0
for case in "0xfe8c1000 4864" "0xff02d000 4800" "0xff799000 4864"; do
  set -- $case
  "$t/t" "$dtb" "$t/out.dtb" "$1" "$2"
  got_reg=$(fdtget -t x "$t/out.dtb" /chosen/framebuffer@fe8c1000 reg)
  got_stride=$(fdtget "$t/out.dtb" /chosen/framebuffer@fe8c1000 stride)
  want_reg="0 $(printf %x $(( $1 ))) 0 $(printf %x $(( $2 * 1600 )))"
  dtc -q -I dtb -O dts "$t/out.dtb" >/dev/null || { echo "FAIL: dtb no longer parses"; fail=1; }
  # everything except the framebuffer node must be untouched
  cmp -s <(fdtget -t s "$t/out.dtb" /chosen bootargs) <(fdtget -t s "$dtb" /chosen bootargs) || { echo "FAIL: bootargs changed"; fail=1; }
  if [ "$got_reg" = "$want_reg" ] && [ "$got_stride" = "$2" ]; then echo "ok   base=$1 pitch=$2 -> reg=<$got_reg> stride=$got_stride"
  else echo "FAIL base=$1 pitch=$2: reg=<$got_reg> (want <$want_reg>) stride=$got_stride"; fail=1; fi
done
rm -rf "$t"; exit $fail
