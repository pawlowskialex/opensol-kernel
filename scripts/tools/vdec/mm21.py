#!/usr/bin/env python3
"""Convert a raw MT6789 decoder frame buffer (vdec.py h264 OUT.bin) to I420
and compare it with a reference decode (runs on the Mac, plain Python).

  mm21.py OUT.bin REF.yuv [OUT.yuv]

OUT.bin.json gives the geometry and the frame count. Converts each frame
from the MM21 block layout (luma 16x32 tiles, CbCr 16x16 tiles, both in
raster order; V4L2_PIX_FMT_MM21) to I420, prints its PSNR against the same
frame of REF.yuv (I420), and writes all frames (default OUT.bin.yuv):
  ffmpeg -f rawvideo -pix_fmt yuv420p -s WxH -i OUT.yuv out.png
"""
import json
import math
import sys


def untile(buf, w, h, tw, th, stride_tiles):
    """Plane of w x h bytes from tiles of tw x th bytes in raster order."""
    out = bytearray(w * h)
    tsize = tw * th
    for y in range(h):
        ty, iy = divmod(y, th)
        for tx in range((w + tw - 1) // tw):
            src = (ty * stride_tiles + tx) * tsize + iy * tw
            n = min(tw, w - tx * tw)
            out[y * w + tx * tw:y * w + tx * tw + n] = buf[src:src + n]
    return out


def nv12_to_i420(y, c, w, h):
    u = bytes(c[0::2][:(w // 2) * (h // 2)])
    v = bytes(c[1::2][:(w // 2) * (h // 2)])
    return bytes(y) + u + v


def psnr(a, b):
    n = min(len(a), len(b))
    se = sum((a[i] - b[i]) ** 2 for i in range(n))
    return float("inf") if se == 0 else 10 * math.log10(255 * 255 * n / se)


def main():
    raw = open(sys.argv[1], "rb").read()
    meta = json.load(open(sys.argv[1] + ".json"))
    ref = open(sys.argv[2], "rb").read()
    w, h, ysize = meta["w"], meta["h"], meta["ysize"]
    stride = (w + 63) // 64 * 64
    cl, cr, ct, cb = [2 * c for c in meta.get("crop", [0, 0, 0, 0])]   # 4:2:0 crop units
    dw, dh = w - cl - cr, h - ct - cb
    fsize, rsize, ylen = ysize * 3 // 2, dw * dh * 3 // 2, dw * dh
    out = bytearray()
    results = meta.get("results", [{}])
    # decode order -> display order (POC; one IDR period per stream)
    order = sorted(range(meta.get("frames", 1)), key=lambda i: results[i].get("poc", i))
    for d, f in enumerate(order):
        fr = raw[f * fsize:(f + 1) * fsize]
        rf = ref[d * rsize:(d + 1) * rsize]
        ybuf, cbuf = fr[:ysize], fr[ysize:]
        y = untile(ybuf, w, h, 16, 32, stride // 16)
        c = untile(cbuf, w, h // 2, 16, 16, stride // 16)
        y = b"".join(y[r * w + cl:r * w + cl + dw] for r in range(ct, ct + dh))
        c = b"".join(c[r * w + cl:r * w + cl + dw] for r in range(ct // 2, (ct + dh) // 2))
        img = nv12_to_i420(y, c, dw, dh)
        info = results[f] if "results" in meta else {}
        print(f"frame {d} (decoded {f}) {info.get('type', '?')}: MM21 PSNR Y {psnr(img[:ylen], rf[:ylen]):6.2f} dB"
              f"  C {psnr(img[ylen:], rf[ylen:]):6.2f} dB")
        out += img
    dst = sys.argv[3] if len(sys.argv) > 3 else sys.argv[1] + ".yuv"
    open(dst, "wb").write(out)
    print("wrote", dst)


if __name__ == "__main__":
    main()
