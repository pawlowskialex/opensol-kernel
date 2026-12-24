#!/bin/sh
# Decoder stress checks, on the tablet (copied to /var/tmp/vdec):
#   sh stress.sh concurrent     8 decodes at once (all codecs, 3 rounds) next
#                               to a long 1080p H.264 one
#   sh stress.sh suspend [N]    N suspend/resume cycles (rtcwake, 5 s) in the
#                               middle of a long 1080p H.264 decode
# Every decode's checksum is compared with the same stream decoded alone.
# Prints OK/FAIL per decode and the kernel messages that look like trouble.
R=/var/tmp/vdec/fluster/resources
V=/var/tmp/vdec

dec() {	# FILE -> md5 of the I420 output
	case $1 in
	*.h264|*.264) d="h264parse ! v4l2slh264dec" ;;
	*.bit|*.bin) d="h265parse ! v4l2slh265dec" ;;
	*.webm) d="matroskademux ! vp9parse ! v4l2slvp9dec" ;;
	*.ivf) d="ivfparse ! v4l2slvp8dec" ;;
	*) d="mpegvideoparse ! v4l2slmpeg2dec" ;;
	esac
	gst-launch-1.0 -q filesrc location="$1" ! $d ! videoconvert ! \
		video/x-raw,format=I420 ! fdsink fd=1 | md5sum | cut -c1-32
}

check() {	# NAME EXPECTED GOT
	[ "$2" = "$3" ] && echo "OK   $1" || echo "FAIL $1 (alone $2, now $3)"
}

trouble() {
	sudo dmesg | grep -i -E "oops|unable to handle|warning:|bug:|iommu|timeout|stall|hung|error" |
		grep -v "unsupported" | tail -20
}

LONG=$V/long1080.h264
LONG_MD5=$(cat $V/long1080.md5 2>/dev/null)
if [ -z "$LONG_MD5" ]; then
	LONG_MD5=$(dec $LONG); echo "$LONG_MD5" > $V/long1080.md5
fi
set -- "${1:-concurrent}" "${2:-3}"

case $1 in
concurrent)
	SET="$V/a4k.h264 $V/a720.ivf $R/VP9-TEST-VECTORS/vp90-2-08-tile-4x4.webm/vp90-2-08-tile-4x4.webm
	     $R/VP9-TEST-VECTORS/vp90-2-02-size-lf-1920x1080.webm/vp90-2-02-size-lf-1920x1080.webm
	     $R/JCT-VC-HEVC_V1/RAP_A_docomo_6/RAP_A_docomo_6.bit
	     $R/JCT-VC-HEVC_V1/WPP_A_ericsson_MAIN10_2/WPP_A_ericsson_MAIN10_2.bit
	     $R/MPEG2_VIDEO-MAIN/TI_c1_2/TI_c1_2.bits"
	for f in $SET; do echo "$(dec $f) $f"; done > /tmp/stress-alone
	sudo dmesg -C
	# the long H.264 decode runs throughout; the set runs 3 times, all at once
	(echo "$(dec $LONG) $LONG" > /tmp/stress-long) &
	lp=$!
	for round in 1 2 3; do
		pids=
		for f in $SET; do
			(echo "$(dec $f) $f" >> /tmp/stress-now) &
			pids="$pids $!"
		done
		for p in $pids; do wait $p; done
	done
	wait $lp
	check long1080 "$LONG_MD5" "$(cut -d' ' -f1 /tmp/stress-long)"
	while read -r m f; do
		grep " $f\$" /tmp/stress-now | while read -r n g; do check "$(basename $f)" "$m" "$n"; done
	done < /tmp/stress-alone
	rm -f /tmp/stress-now /tmp/stress-long /tmp/stress-alone
	;;
suspend)
	sudo dmesg -C
	i=1
	while [ $i -le $2 ]; do
		dec $LONG > /tmp/stress-long &
		sleep 2
		sudo rtcwake -d rtc0 -m mem -s 5 > /dev/null 2>&1
		wait
		check "long1080 across suspend $i" "$LONG_MD5" "$(cat /tmp/stress-long)"
		i=$((i + 1))
	done
	rm -f /tmp/stress-long
	;;
esac
echo "kernel:"; trouble
