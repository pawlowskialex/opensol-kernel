#!/usr/bin/env python3
"""Fuzz the kernel decoder through GStreamer, on the tablet:

  python3 -I fuzz.py CODEC ITERATIONS [SEED]     (CODEC: h264 vp8 vp9 h265 mpeg2)

Each iteration takes a conformance vector of that codec (fluster resources
in /var/tmp/vdec/fluster/resources), corrupts it (byte flips, zeroed or
duplicated runs, truncation; IVF frame headers are kept so that the damage
reaches the decoder rather than the demuxer) and decodes it with gst-dec.sh
under a timeout. After every iteration the kernel log is checked for oopses,
WARNs, IOMMU faults and hung tasks; every CHECK_EVERY iterations a clean
vector is decoded and its checksum compared, which shows that the decoder
recovered. Prints one line per iteration and a summary; the mutated inputs
of bad iterations are kept in /var/tmp/vdec/fuzz-keep/.
"""
import hashlib
import json
import os
import random
import shutil
import struct
import subprocess
import sys
import time

RES = "/var/tmp/vdec/fluster/resources"
GST = "/var/tmp/vdec/gst-dec.sh"
KEEP = "/var/tmp/vdec/fuzz-keep"
TIMEOUT = 60
CHECK_EVERY = 10
BAD = ("Unable to handle", "Internal error", "Oops", "WARNING:", "BUG:", "Call trace",
       "iommu", "smi", "hung_task", "blocked for more than", "rcu_sched", "watchdog")

SUITES = "/var/tmp/vdec/fluster/test_suites"
# codec: (suite JSON, container); vectors the hardware can't decode are left out
CORPUS = {
    "h264": ("h.264/JVT-AVC_V1.json", "annexb"),
    "vp8": ("vp8/VP8-TEST-VECTORS.json", "ivf"),
    "vp9": ("vp9/VP9-TEST-VECTORS.json", "webm"),
    "h265": ("h.265/JCT-VC-HEVC_V1.json", "annexb"),
    "mpeg2": ("mpeg2v/MPEG2_VIDEO-MAIN.json", "annexb"),
}
SKIP = ("FM1_", "FM2_", "SP1_", "sp2_", "PICSIZE", "TSUNEQBD", "vp91-")


def vectors(codec):
    suite = json.load(open(os.path.join(SUITES, CORPUS[codec][0])))
    out = []
    for v in suite["test_vectors"]:
        f = os.path.join(RES, suite["name"], v["name"], v["input_file"])
        if (os.path.isfile(f) and os.path.getsize(f) < 4 << 20 and
                v.get("output_format", "yuv420p") in ("yuv420p", "yuv420p10le") and
                not any(k in v["name"] for k in SKIP)):
            out.append(f)
    return sorted(out)


def ivf_frames(d):
    """offsets of IVF frame payloads: [(start, size)]"""
    out, pos = [], struct.unpack_from("<H", d, 6)[0]
    while pos + 12 <= len(d):
        size = struct.unpack_from("<I", d, pos)[0]
        out.append((pos + 12, min(size, len(d) - pos - 12)))
        pos += 12 + size
    return out


def mutate(d, container, rnd):
    d = bytearray(d)
    if container == "ivf":
        frames = [f for f in ivf_frames(bytes(d)) if f[1] > 0]
        regions = frames[1:] or frames      # usually keep the key frame intact
    elif container == "webm":
        regions = [(len(d) // 10, len(d) - len(d) // 10)]  # leave the EBML header
    else:
        regions = [(64, len(d) - 64)]       # parameter sets mostly survive
    kind = rnd.choice(["flip", "flip", "flip", "zero", "dup", "trunc"])
    for _ in range(rnd.randint(1, 20)):
        start, size = rnd.choice(regions)
        if size < 2:
            continue
        p = start + rnd.randrange(size)
        if kind == "flip":
            d[p] ^= 1 << rnd.randrange(8)
        elif kind == "zero":
            n = min(rnd.randint(1, 64), start + size - p)
            d[p:p + n] = bytes(n)
        elif kind == "dup" and container == "annexb":
            n = rnd.randint(1, 512)
            d[p:p] = d[p:p + n]
        elif kind == "trunc" and container == "annexb":
            del d[p:p + rnd.randint(1, 4096)]
        else:
            d[p] = rnd.randrange(256)
    return bytes(d), kind


def gst_codec(codec, path):
    # WebM VP9 goes through matroskademux: gst-dec.sh handles IVF only
    if path.endswith(".webm"):
        return ["gst-launch-1.0", "-q", "filesrc", f"location={path}", "!", "matroskademux",
                "!", "vp9parse", "!", "v4l2slvp9dec", "!", "videoconvert", "!",
                "video/x-raw,format=I420", "!", "filesink", "location=/tmp/fz.yuv"]
    return ["sh", GST, path, "/tmp/fz.yuv", codec]


def decode(codec, path):
    t = time.time()
    try:
        r = subprocess.run(gst_codec(codec, path), capture_output=True, timeout=TIMEOUT)
        rc = r.returncode
    except subprocess.TimeoutExpired:
        subprocess.run(["pkill", "-9", "-f", "gst-launch-1.0"])
        rc = "TIMEOUT"
    return rc, time.time() - t


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def kmsg():
    r = subprocess.run(["sudo", "dmesg", "-c"], capture_output=True, text=True)
    return [l for l in r.stdout.splitlines() if any(b.lower() in l.lower() for b in BAD)]


def main():
    codec, n = sys.argv[1], int(sys.argv[2])
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else int(time.time())
    rnd = random.Random(seed)
    files = vectors(codec)
    container = CORPUS[codec][1]
    os.makedirs(KEEP, exist_ok=True)
    clean = files[0]
    decode(codec, clean)
    ref = md5("/tmp/fz.yuv")
    kmsg()
    stats = {"ok": 0, "err": 0, "timeout": 0, "kernel": 0, "unrecovered": 0}
    print(f"{codec}: {len(files)} vectors, seed {seed}, clean check {os.path.basename(clean)}")
    for i in range(n):
        src = rnd.choice(files)
        ext = os.path.splitext(src)[1]
        kind_of = {".ivf": "ivf", ".webm": "webm"}.get(ext, container)
        with open(src, "rb") as f:
            data, kind = mutate(f.read(), kind_of, rnd)
        path = f"/tmp/fz{ext}"
        with open(path, "wb") as f:
            f.write(data)
        rc, dt = decode(codec, path)
        bad = kmsg()
        stats["timeout" if rc == "TIMEOUT" else "ok" if rc == 0 else "err"] += 1
        line = f"{i:4d} {os.path.basename(src)[:36]:36s} {kind:5s} rc={rc} {dt:5.1f}s"
        if bad:
            stats["kernel"] += 1
            line += " KERNEL: " + " | ".join(bad[:3])
        if bad or rc == "TIMEOUT":
            shutil.copy(path, os.path.join(KEEP, f"{codec}-{seed}-{i}{ext}"))
        if (i + 1) % CHECK_EVERY == 0 or bad or rc == "TIMEOUT":
            decode(codec, clean)
            if md5("/tmp/fz.yuv") != ref:
                stats["unrecovered"] += 1
                line += " CLEAN DECODE DIFFERS"
        print(line, flush=True)
    print(f"{codec} summary: {n} runs, " + ", ".join(f"{k} {v}" for k, v in stats.items()))


if __name__ == "__main__":
    main()
