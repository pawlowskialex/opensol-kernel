#!/usr/bin/env python3
"""On the tablet: per-frame, per-field luma PSNR of the kernel's MPEG-2
decode (GStreamer, gst-dec.sh) against the ISO reference decoder
(/var/tmp/vdec/bin/mpeg2decode), and the stream's picture types/structures:

  python3 -I m2fld.py VECTOR_FILE

-I: /var/tmp/vdec has a bisect.py that shadows the standard module.
"""
import glob, math, os, subprocess, sys, tempfile
src = sys.argv[1]
d = open(src, 'rb').read()
i = d.find(b'\x00\x00\x01\xb3')
w = (d[i+4] << 4) | (d[i+5] >> 4); h = ((d[i+5] & 15) << 8) | d[i+6]
types = []
j = 0
while True:
    j = d.find(b'\x00\x00\x01\x00', j)
    if j < 0: break
    types.append(' IPB'[(d[j+5] >> 3) & 7]); j += 4
exts = []
j = 0
while True:
    j = d.find(b'\x00\x00\x01\xb5', j)
    if j < 0: break
    if d[j+4] >> 4 == 8: exts.append(d[j+6] & 3)
    j += 4
t = tempfile.mkdtemp()
subprocess.run(['/var/tmp/vdec/bin/mpeg2decode', '-b', src, '-f', '-r', '-o0', t + '/rec%d'], check=True, capture_output=True)
subprocess.run(['sh', '/var/tmp/vdec/gst-dec.sh', src, t + '/ours.yuv', 'mpeg2'], check=True, capture_output=True)
ours = open(t + '/ours.yuv', 'rb').read()
fs = w * h * 3 // 2
n = len(glob.glob(t + '/rec*.Y'))
print(f'{w}x{h}, {n} frames; pictures (coding type/structure 1=top 2=bot 3=frame):',
      ' '.join(f'{a}{b}' for a, b in zip(types, exts)))
for k in range(n):
    ry = open(f'{t}/rec{k}.Y', 'rb').read()
    oy = ours[k * fs: k * fs + w * h]
    res = []
    for par in (0, 1):
        se = 0
        for y in range(par, h, 2):
            a = ry[y*w:(y+1)*w]; b = oy[y*w:(y+1)*w]
            if a != b: se += sum((p - q) ** 2 for p, q in zip(a, b))
        res.append(99.0 if se == 0 else 10 * math.log10(255**2 * w * (h // 2) / se))
    print(f'frame {k}: top {res[0]:5.1f} dB  bottom {res[1]:5.1f} dB')
