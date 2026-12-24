"""Decode throughput and CPU load per codec, on the tablet (streams in
/var/tmp/vdec, generated with ffmpeg testsrc2 + noise; see docs/video.md):
   python3 -I perf.py"""
import subprocess, time, os, resource
os.chdir('/var/tmp/vdec')
tests = [("H.264 1080p 8 Mb/s", "b1080.h264", "h264parse ! v4l2slh264dec", 300),
         ("H.264 1080p long (x264)", "long1080.h264", "h264parse ! v4l2slh264dec", 900),
         ("H.264 4K 25 Mb/s", "b4k.h264", "h264parse ! v4l2slh264dec", 120),
         ("VP8 720p", "a720.ivf", "ivfparse ! v4l2slvp8dec", 60),
         ("HEVC 4K 25 Mb/s", "a4k.h265", "h265parse ! v4l2slh265dec", 120),
         ("VP9 4K 25 Mb/s", "a4k-vp9.ivf", "ivfparse ! vp9parse ! v4l2slvp9dec", 120)]
for name, f, dec, n in tests:
    cmd = f"gst-launch-1.0 -q filesrc location={f} ! {dec} ! fakevideosink sync=false"
    r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    t = time.time(); subprocess.run(cmd, shell=True, check=True); t = time.time() - t
    r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime)
    if n is None:
        out = subprocess.run(f"gst-launch-1.0 -q filesrc location={f} ! {dec} ! fakevideosink sync=false silent=false -v 2>/dev/null | grep -c 'chain'", shell=True, capture_output=True, text=True).stdout
        n = int(out.strip() or 0)
    print(f"{name}: {n} frames in {t:.2f} s = {n/t:.0f} fps, CPU {cpu/t*100:.0f}% of one core")
