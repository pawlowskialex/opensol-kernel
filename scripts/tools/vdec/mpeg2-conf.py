#!/usr/bin/env python3
"""MPEG-2 conformance on the tablet without fluster's reference mode:

  mpeg2-conf.py RESOURCES_DIR [NAME...]

For every vector of fluster's MPEG2_VIDEO-MAIN suite (or the NAMEs given),
decode with the ISO reference decoder (mpeg2decode -r: double-precision
IDCT, as fluster runs it; binary in /var/tmp/vdec/bin) and with the kernel
decoder through GStreamer (gst-dec.sh ... mpeg2), and compare checksums and,
if they differ, frame counts and the worst luma PSNR. Prints one line per
vector and a summary.
"""
import glob
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile

SUITE = "/var/tmp/vdec/fluster/test_suites/mpeg2v/MPEG2_VIDEO-MAIN.json"
REF = "/var/tmp/vdec/bin/mpeg2decode"
GST = "/var/tmp/vdec/gst-dec.sh"


def ref_decode(src, dst, tmp):
    subprocess.run([REF, "-b", src, "-f", "-r", "-o0", os.path.join(tmp, "rec%d")],
                   check=True, capture_output=True, timeout=600)
    n = len(glob.glob(os.path.join(tmp, "rec*.Y")))
    with open(dst, "wb") as out:
        for i in range(n):
            for p in "YUV":
                with open(os.path.join(tmp, f"rec{i}.{p}"), "rb") as f:
                    out.write(f.read())
    return n


def md5(path):
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def worst_psnr(a, b, frame):
    da, db = open(a, "rb").read(), open(b, "rb").read()
    worst = math.inf
    for off in range(0, min(len(da), len(db)) - frame + 1, frame):
        fa, fb = da[off:off + frame * 2 // 3], db[off:off + frame * 2 // 3]
        se = sum((x - y) ** 2 for x, y in zip(fa, fb))
        if se:
            worst = min(worst, 10 * math.log10(255 * 255 * len(fa) / se))
    return worst, len(da) // frame, len(db) // frame


def size_of(src):
    """Frame size in bytes from the sequence header (00 00 01 b3)."""
    d = open(src, "rb").read(4096)
    i = d.find(b"\x00\x00\x01\xb3")
    w = (d[i + 4] << 4) | (d[i + 5] >> 4)
    h = ((d[i + 5] & 15) << 8) | d[i + 6]
    return w * h * 3 // 2


def main():
    res = sys.argv[1]
    names = sys.argv[2:]
    vectors = json.load(open(SUITE))["test_vectors"]
    ok = 0
    run = 0
    for v in vectors:
        if names and v["name"] not in names:
            continue
        src = os.path.join(res, "MPEG2_VIDEO-MAIN", v["name"], v["input_file"])
        run += 1
        with tempfile.TemporaryDirectory(dir="/var/tmp") as tmp:
            ref, out = os.path.join(tmp, "ref.yuv"), os.path.join(tmp, "out.yuv")
            try:
                ref_decode(src, ref, tmp)
            except Exception as e:  # noqa: BLE001
                print(f"{v['name']:20} REF-FAIL {e}")
                continue
            r = subprocess.run(["sh", GST, src, out, "mpeg2"], capture_output=True, timeout=600)
            if r.returncode or not os.path.exists(out):
                print(f"{v['name']:20} ER")
                continue
            if md5(ref) == md5(out):
                ok += 1
                print(f"{v['name']:20} OK")
            else:
                p, nr, no = worst_psnr(ref, out, size_of(src))
                print(f"{v['name']:20} KO frames ref {nr} ours {no}, worst Y PSNR {p:.2f} dB")
    print(f"{ok}/{run} identical")


if __name__ == "__main__":
    main()
