import os
import sys
from PIL import Image, ImageFilter, ImageEnhance

SRC = sys.argv[1]
OUTDIR = sys.argv[2]
N = int(sys.argv[3]) if len(sys.argv) > 3 else 36
W, H = 768, 1280

os.makedirs(OUTDIR, exist_ok=True)
base = Image.open(SRC).convert("RGB").resize((W, H), Image.LANCZOS)


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


for i in range(N):
    t = i / max(N - 1, 1)
    # 0-0.72 保持模糊几乎不动，0.72-0.86 突然对焦，之后轻微推进
    focus = smooth((t - 0.72) / 0.14)
    push = smooth((t - 0.80) / 0.20)

    z = 1.0 + 0.09 * push
    cw, ch = int(W / z), int(H / z)
    cx, cy = W // 2, int(H * 0.33)
    x0 = max(0, min(W - cw, cx - cw // 2))
    y0 = max(0, min(H - ch, cy - ch // 2))
    fr = base.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.LANCZOS)

    sig = 1.35 - 1.15 * focus
    if sig > 0.05:
        fr = fr.filter(ImageFilter.GaussianBlur(sig))

    fr = ImageEnhance.Brightness(fr).enhance(1.0 + 0.05 * focus)
    fr.save(os.path.join(OUTDIR, "g%03d.png" % i))

print("frames", N, "->", OUTDIR)
