#!/usr/bin/env bash
# Export one series for sending, without the Signed-off-by the generators
# add for Alex (kernel policy: an AI must not add Signed-off-by; the human
# signs after review). Other sign-offs (e.g. Arseniy's in 02) are kept.
#
#   prepare-send.sh <series-dir-name>   e.g. 24-mt6358-auxadc
#
# Output: out/send/<series>/*.patch (from patches/<series>/, which the export
# scripts keep in sync with the branches) plus the series' cover-letter.md.
# Then, after review, in a kernel tree at the base:
#   git am out/send/<series>/*.patch
#   git rebase --exec 'git commit --amend --no-edit -s' <base>
# and send with git send-email or b4 (cover letter from cover-letter.md).
set -euo pipefail
cd "$(dirname "$0")/../.."
s=${1:?series directory name under patches/}
src=patches/$s dst=out/send/$s
[ -d "$src" ] || { echo "no $src" >&2; exit 1; }
rm -rf "$dst"; mkdir -p "$dst"
n=0
for f in "$src"/*.patch; do
    # drop only Alex's own sign-off; a Co-developed-by of his stays and gets
    # its Signed-off-by back from `commit -s` (which appends at the end)
    sed '/^Signed-off-by: Alex Pawlowski <pawlowski.alx@gmail.com>$/d' "$f" > "$dst/$(basename "$f")"
    n=$((n + 1))
done
[ -f "$src/cover-letter.md" ] && cp "$src/cover-letter.md" "$dst/"
echo "$dst: $n patches$( [ -f "$dst/cover-letter.md" ] && echo ' + cover letter')"
grep -l "^Co-developed-by: Alex Pawlowski" "$dst"/*.patch 2>/dev/null |
    sed 's/^/note: Co-developed-by without Signed-off-by until signed: /' || true
