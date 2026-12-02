import os
import sys
import numpy as np
from PIL import Image, ImageFilter

SRC = sys.argv[1]
OUTDIR = sys.argv[2]
N = int(sys.argv[3]) if len(sys.argv) > 3 else 36
W, H = 768, 1280
MAX_SHRINK = 0.38
MAX_ROLL = -9.0
MAX_BLUR = 1.15

os.makedirs(OUTDIR, exist_ok=True)


def coeffs(dst, src):
    m = []
    for (x, y), (u, v) in zip(dst, src):
        m.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        m.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    A = np.array(m, dtype=float)
    B = np.array(src, dtype=float).reshape(8)
    return np.linalg.solve(A, B)


base = Image.open(SRC).convert("RGB")
sw, sh = base.size
scale = max(W / sw, H / sh)
nw, nh = int(sw * scale + 0.5), int(sh * scale + 0.5)
base = base.resize((nw, nh), Image.LANCZOS)
base = base.crop(((nw - W) // 2, (nh - H) // 2,
                  (nw - W) // 2 + W, (nh - H) // 2 + H))

FILL = (246, 248, 252)
src_quad = [(0, 0), (W, 0), (W, H), (0, H)]

for i in range(N):
    t = i / max(N - 1, 1)
    e = 1 - (1 - t) ** 2
    inset = int(W * MAX_SHRINK * e / 2)
    dst_quad = [(inset, 0), (W - inset, 0), (W, H), (0, H)]
    c = coeffs(dst_quad, src_quad)
    fr = base.transform((W, H), Image.PERSPECTIVE, c, Image.BICUBIC, fillcolor=FILL)
    roll = MAX_ROLL * e
    if abs(roll) > 0.05:
        fr = fr.rotate(roll, resample=Image.BICUBIC, expand=False, fillcolor=FILL)
    sig = MAX_BLUR * e
    if sig > 0.1:
        fr = fr.filter(ImageFilter.GaussianBlur(sig))
    fr.save(os.path.join(OUTDIR, "f%03d.png" % i))

print("frames", N, "->", OUTDIR)
