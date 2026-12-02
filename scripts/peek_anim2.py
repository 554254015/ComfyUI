"""探头动画：头从画面右侧探入，带歪头与推近，附投影。

用法: python peek_anim2.py <bg> <head_rgba> <outdir> <frames>
"""
import sys
import os
import math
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

    # 最终落位与尺寸
    END_CX, END_CY = W * 0.66, H * 0.40
    END_SCALE = 1.18
    START_CX = W + head0.width * 0.55
    START_CY = END_CY + H * 0.05

    for i in range(N):
        t = i / max(N - 1, 1)
        p = 0.0 if t < 0.22 else smooth((t - 0.22) / 0.50)

        cx = START_CX + (END_CX - START_CX) * p
        cy = START_CY + (END_CY - START_CY) * p
        ang = 6.0 - 20.0 * p
        sc = 0.92 + (END_SCALE - 0.92) * p

        hw = int(head0.width * sc)
        hh = int(head0.height * sc)
        head = head0.resize((hw, hh), Image.LANCZOS).rotate(
            ang, resample=Image.BICUBIC, expand=True)

        # 滑入阶段整体轻微模糊，落定后清晰
        blur = 2.2 * (1 - p)
        if blur > 0.05:
            head = head.filter(ImageFilter.GaussianBlur(blur))

        frame = bg.copy()
        x = int(cx - head.width / 2)
        y = int(cy - head.height / 2)

        # 投影：遮罩下移偏移后模糊压暗
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        mask = head.split()[3]
        dark = Image.new("RGBA", head.size, (30, 40, 60, 120))
        sh.paste(dark, (x + 14, y + 22), mask)
        sh = sh.filter(ImageFilter.GaussianBlur(26))
        frame = Image.alpha_composite(frame.convert("RGBA"), sh).convert("RGB")

        frame.paste(head, (x, y), head)
        frame.save(os.path.join(outdir, f"h{i:03d}.png"))

    # 对比拼图
    picks = [0, int(N * 0.35), int(N * 0.55), int(N * 0.75), N - 1]
    th = 460
    tiles = []
    for i in picks:
        im = Image.open(os.path.join(outdir, f"h{i:03d}.png"))
        w = int(im.width * th / im.height)
        tiles.append(im.resize((w, th), Image.LANCZOS))
    gap = 10
    board = Image.new("RGB", (sum(t.width for t in tiles) + gap * (len(tiles) - 1), th), (20, 20, 24))
    x = 0
    for t in tiles:
        board.paste(t, (x, 0))
        x += t.width + gap
    board.save(os.path.join(os.path.dirname(outdir.rstrip("/\\")) or ".", "peek2_cmp.png"))
    print(f"peek {N} -> {outdir}")


if __name__ == "__main__":
    main()
