#!/usr/bin/env bash
# Run every decoder conformance suite on the tablet (fluster + GStreamer
# v4l2sl*dec; MPEG-2 through mpeg2-conf.py) and summarize:
#   scripts/tools/vdec/regress.sh TAG
# Results: out/vdec/regress-TAG/{SUITE.txt,summary.txt}. ~25 minutes.
set -uo pipefail
here="$(cd "$(dirname "$0")/../../.." && pwd)"
tag=$1
out="$here/out/vdec/regress-$tag"
mkdir -p "$out"
dc1() { "$here/scripts/dc1" "$@"; }
run() {	# run SUITE_DIR SUITE DECODER
	dc1 "cd /var/tmp/vdec/fluster && python3 fluster.py -ne -tsd test_suites/$1 -r resources -o /var/tmp/vdec/fl-out run -d $3 -ts $2 -j 1 -t 120 -s 2>&1" > "$out/$2.txt"
	echo "$2: $(grep '^Ran' "$out/$2.txt") | failing: $(grep -E '^\|[A-Za-z0-9_.-]+\|' "$out/$2.txt" | grep -v '|OK|' | grep -v 'Test|\|TOTAL\|^|-\|PASSED\|FAILED\|Profile\|_PROFILE\|^|MAIN\|^|HIGH\|BASELINE\|EXTENDED' | cut -d'|' -f2 | tr '\n' ' ')" | tee -a "$out/summary.txt"
}
: > "$out/summary.txt"
dc1 'sudo dmesg -C'
run h.264 JVT-AVC_V1 GStreamer-H.264-V4L2SL
run h.264 JVT-FR-EXT GStreamer-H.264-V4L2SL
run vp8 VP8-TEST-VECTORS GStreamer-VP8-V4L2SL
run vp9 VP9-TEST-VECTORS GStreamer-VP9-V4L2SL
run vp9 VP9-TEST-VECTORS-HIGH GStreamer-VP9-V4L2SL
run h.265 JCT-VC-HEVC_V1 GStreamer-H.265-V4L2SL
dc1 'cd /var/tmp/vdec && python3 -I mpeg2-conf.py /var/tmp/vdec/fluster/resources 2>&1' > "$out/MPEG2_VIDEO-MAIN.txt"
echo "MPEG2_VIDEO-MAIN: $(tail -1 "$out/MPEG2_VIDEO-MAIN.txt"), >= 55 dB: $(awk '/KO/ && $(NF-1)+0 >= 55' "$out/MPEG2_VIDEO-MAIN.txt" | wc -l | tr -d ' ')" | tee -a "$out/summary.txt"
dc1 'cd /var/tmp/vdec && sh gst-dec.sh long1080.h264 /tmp/o.yuv && md5sum /tmp/o.yuv && rm /tmp/o.yuv' | sed 's/^/long1080 md5 (expect 3adc6aec...): /' | tee -a "$out/summary.txt"
dc1 'sudo dmesg | grep -v "^$" | sed "s/^\[[ 0-9.]*\]//" | sed "s/src_buf\[[0-9]*\].*//" | sort | uniq -c | sort -rn | head -20' > "$out/dmesg.txt"
echo "kernel log lines: $(wc -l < "$out/dmesg.txt"), oops/warn: $(grep -c -i 'oops\|cut here\|BUG' "$out/dmesg.txt")" | tee -a "$out/summary.txt"
