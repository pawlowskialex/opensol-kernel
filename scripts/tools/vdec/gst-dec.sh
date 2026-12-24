#!/bin/sh
# Decode a file with the kernel's stateless decoder through GStreamer to
# I420, on the tablet:
#   gst-dec.sh IN OUT.yuv [h264|vp8|vp9|h265|mpeg2]
# (fluster runs the same elements; this is for single files.) VP8/VP9 come
# in IVF, the others as elementary streams.
case "${3:-h264}" in
h264)  dec="h264parse ! v4l2slh264dec" ;;
h265)  dec="h265parse ! v4l2slh265dec" ;;
vp8)   dec="ivfparse ! v4l2slvp8dec" ;;
vp9)   dec="ivfparse ! vp9parse ! v4l2slvp9dec" ;;
mpeg2) dec="mpegvideoparse ! v4l2slmpeg2dec" ;;
*)     echo "unknown codec $3" >&2; exit 2 ;;
esac
exec gst-launch-1.0 -q filesrc location="$1" ! $dec ! \
    videoconvert ! video/x-raw,format=I420 ! filesink location="$2"
