import os
import sys
from PIL import Image, ImageFilter, ImageEnhance

BG = sys.argv[1]
HEAD = sys.argv[2]
OUTDIR = sys.argv[3]
N = int(sys.argv[4]) if len(sys.argv) > 4 else 40
W, H = 768, 1280

os.makedirs(OUTDIR, exist_ok=True)

bg = Image.open(BG).convert("RGB").resize((W, H), Image.LANCZOS)
head = Image.open(HEAD).convert("RGBA")
hw = 470
head = head.resize((hw, int(head.height * hw / head.width)), Image.LANCZOS)

START_X = W + 60
END_X = 300
BASE_Y = 130


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


for i in range(N):
    t = i / max(N - 1, 1)
    # 前 25% 静止（等她探头），之后 25%-80% 快速滑入，末尾轻微回弹
    if t < 0.25:
        p = 0.0
    else:
        p = smooth((t - 0.25) / 0.55)
    x = int(START_X + (END_X - START_X) * p)
    # 进入时略微上扬再落定
    y = int(BASE_Y + 26 * (1 - p) - 6 * p)

    fr = bg.copy()
    if p > 0.001:
        layer = head.copy()
        # 滑入过程中先虚后实
        sig = 3.2 * (1 - p)
        if sig > 0.1:
            a = layer.getchannel("A").filter(ImageFilter.GaussianBlur(sig))
            layer.putalpha(a)
            rgb = layer.convert("RGB").filter(ImageFilter.GaussianBlur(sig * 0.6)).convert("RGBA")
            rgb.putalpha(a)
            layer = rgb
        fr.paste(layer, (x, y), layer)

    # 倒地后整体略微欠曝再回正
    br = 0.94 + 0.06 * smooth(t)
    fr = ImageEnhance.Brightness(fr).enhance(br)
    fr.save(os.path.join(OUTDIR, "h%03d.png" % i))

print("peek anim", N, "->", OUTDIR)
