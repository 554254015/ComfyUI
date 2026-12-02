import sys
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

SRC = sys.argv[1]
OUT = sys.argv[2]
W, H = 768, 1280
# 上边缘收窄比例（0=不变形，0.5=收到一半宽）
SHRINK = float(sys.argv[3]) if len(sys.argv) > 3 else 0.26
ROLL = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0


def coeffs(dst, src):
    m = []
    for (x, y), (u, v) in zip(dst, src):
        m.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        m.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    A = np.array(m, dtype=float)
    B = np.array(src, dtype=float).reshape(8)
    res = np.linalg.solve(A, B)
    return res


src = Image.open(SRC).convert("RGB")
# 先把源图铺满目标尺寸（等比放大后居中裁切）
sw, sh = src.size
scale = max(W / sw, H / sh)
nw, nh = int(sw * scale + 0.5), int(sh * scale + 0.5)
src = src.resize((nw, nh), Image.LANCZOS)
src = src.crop(((nw - W) // 2, (nh - H) // 2, (nw - W) // 2 + W, (nh - H) // 2 + H))

# 目标四角：上边收窄，下边保持
inset = int(W * SHRINK / 2)
dst_quad = [(inset, 0), (W - inset, 0), (W, H), (0, H)]
src_quad = [(0, 0), (W, 0), (W, H), (0, H)]

c = coeffs(dst_quad, src_quad)
out = src.transform((W, H), Image.PERSPECTIVE, c, Image.BICUBIC,
                    fillcolor=(246, 248, 252))

if ROLL:
    out = out.rotate(ROLL, resample=Image.BICUBIC, expand=False, fillcolor=(246, 248, 252))

out.save(OUT, quality=95)
print("saved", OUT, out.size, "shrink", SHRINK, "roll", ROLL)
