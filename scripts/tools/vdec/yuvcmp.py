#!/usr/bin/env python3
"""Compare two I420 files frame by frame (plain Python).

  yuvcmp.py WIDTH HEIGHT A.yuv B.yuv

Prints one line per frame: identical, or the luma/chroma PSNR and the first
differing macroblock; a summary line at the end.
"""
import math
import sys


def psnr(a, b):
    se = sum((x - y) ** 2 for x, y in zip(a, b))
    return float("inf") if se == 0 else 10 * math.log10(255 * 255 * len(a) / se)


def main():
    w, h = int(sys.argv[1]), int(sys.argv[2])
    a, b = open(sys.argv[3], "rb").read(), open(sys.argv[4], "rb").read()
    fs, ys = w * h * 3 // 2, w * h
    n = min(len(a), len(b)) // fs
    bad = 0
    for f in range(n):
        fa, fb = a[f * fs:(f + 1) * fs], b[f * fs:(f + 1) * fs]
        if fa == fb:
            print(f"frame {f}: identical")
            continue
        bad += 1
        first = next(i for i in range(ys) if fa[i] != fb[i]) if fa[:ys] != fb[:ys] else None
        where = f"first luma diff at MB ({first % w // 16}, {first // w // 16})" if first is not None else "luma identical"
        print(f"frame {f}: Y {psnr(fa[:ys], fb[:ys]):.2f} dB C {psnr(fa[ys:], fb[ys:]):.2f} dB, {where}")
    print(f"{n} frames compared ({len(a) // fs} vs {len(b) // fs}), {bad} differ")


if __name__ == "__main__":
    main()
