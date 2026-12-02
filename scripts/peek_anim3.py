"""探头动画 v3：头从右侧快速探入，带运动模糊、投影、落定后推近。

用法: python peek_anim3.py <bg> <head_rgba> <outdir> <frames>
"""
import sys
import os
import numpy as np
from PIL import Image, ImageFilter


def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def main():
    bg_path, head_path, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
    N = int(sys.argv[4]) if len(sys.argv) > 4 else 48
    os.makedirs(outdir, exist_ok=True)

    bg = Image.open(bg_path).convert("RGB")
    W, H = bg.size
    head0 = Image.open(head_path).convert("RGBA")
    hw0, hh0 = head0.size

    T_IN, T_OUT = 0.26, 0.56          # 滑入起止
    END_CX, END_CY = W * 0.665, H * 0.405
    START_CX = W + hw0 * 0.55
    START_CY = END_CY + H * 0.045
    S0, S1 = 1.72, 1.92

    for i in range(N):
        t = i / max(N - 1, 1)
        p = 0.0 if t < T_IN else smooth((t - T_IN) / (T_OUT - T_IN))

        # 落定后的整帧推近
        push = 1.0 + 0.045 * smooth((t - 0.62) / 0.38)

        if p <= 0.0:
            frame = bg
        else:
            cx = START_CX + (END_CX - START_CX) * p
            cy = START_CY + (END_CY - START_CY) * p
            sc = S0 + (S1 - S0) * p
            ang = -2.0 - 3.0 * p

            hw, hh = int(hw0 * sc), int(hh0 * sc)
            head = head0.resize((hw, hh), Image.LANCZOS).rotate(
                ang, resample=Image.BICUBIC, expand=True)

            # 滑入阶段水平方向运动模糊
            speed = 0.0
            if 0 < p < 1:
                speed = 1.0 - abs(p - 0.5) * 2
            if speed > 0.02:
                head = head.filter(ImageFilter.GaussianBlur(9 * speed))

            frame = bg.copy()
            x = int(cx - head.width / 2)
            y = int(cy - head.height / 2)

            # 逆光边缘光：沿 alpha 轮廓叠一层暖白
            a = head.split()[3]
            grown = a.filter(ImageFilter.MaxFilter(9))
            rim = Image.new("L", head.size, 0)
            rim.paste(grown, (0, 0))
            rim = Image.composite(rim, Image.new("L", head.size, 0), a.point(lambda v: 255 - v))
            rim = rim.filter(ImageFilter.GaussianBlur(4)).point(lambda v: int(v * 0.55))
            glow = Image.new("RGBA", head.size, (255, 248, 232, 255))
            glow.putalpha(rim)
            head = Image.alpha_composite(head, glow)

            frame.paste(head, (x, y), head)

        if push > 1.0005:
            nw, nh = int(W * push), int(H * push)
            frame = frame.resize((nw, nh), Image.BICUBIC).crop(
                ((nw - W) // 2, (nh - H) // 2, (nw - W) // 2 + W, (nh - H) // 2 + H))

        frame.save(os.path.join(outdir, f"h{i:03d}.png"))

    picks = [0, int(N * 0.30), int(N * 0.42), int(N * 0.55), int(N * 0.72), N - 1]
    th = 440
    tiles = []
    for i in picks:
        im = Image.open(os.path.join(outdir, f"h{i:03d}.png"))
        w = int(im.width * th / im.height)
        tiles.append(im.resize((w, th), Image.LANCZOS))
    gap = 8
    board = Image.new("RGB", (sum(t.width for t in tiles) + gap * (len(tiles) - 1), th), (20, 20, 24))
    x = 0
    for t in tiles:
        board.paste(t, (x, 0))
        x += t.width + gap
    out_cmp = os.path.join(os.path.dirname(outdir.rstrip("/\\")) or ".", "peek3_cmp.png")
    board.save(out_cmp)
    print(f"peek3 {N} -> {outdir}")


if __name__ == "__main__":
    main()
