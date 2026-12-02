"""倒地视角背景：地平线下压(仰面躺地) + 上边收窄 + 侧倾，自动防露边。

用法: python fall_bg2.py <src> <out> <TOP_Y> <BOT_Y> <PITCH> <ROLL>
  TOP_Y  源图顶边落在输出的 y（相对画布高），越大天空越多
  BOT_Y  源图底边落在输出的 y，需 > 1
  PITCH  上边收窄比例 0~0.4
  ROLL   侧倾角度（度）
"""
import sys
import math
import numpy as np
from PIL import Image


def solve_coeffs(dst, src):
    m = []
    for (x, y), (u, v) in zip(dst, src):
        m.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        m.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    A = np.array(m, dtype=float)
    B = np.array(src, dtype=float).reshape(8)
    return np.linalg.solve(A, B)


def rot(p, cx, cy, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    x, y = p[0] - cx, p[1] - cy
    return (x * c - y * s + cx, x * s + y * c + cy)


def safe_zoom(W, H, deg):
    a = math.radians(abs(deg))
    c, s = math.cos(a), math.sin(a)
    return max(c + (H / W) * s, c + (W / H) * s) * 1.06


def main():
    src_path, out_path = sys.argv[1], sys.argv[2]
    top_y = float(sys.argv[3])
    bot_y = float(sys.argv[4])
    pitch = float(sys.argv[5])
    roll = float(sys.argv[6])

    im = Image.open(src_path).convert("RGB")
    W, H = im.size
    cx, cy = W / 2, H / 2

    in_top = W * pitch
    out_bot = W * 0.08
    quad = [
        (in_top, H * top_y),
        (W - in_top, H * top_y),
        (W + out_bot, H * bot_y),
        (-out_bot, H * bot_y),
    ]
    z = safe_zoom(W, H, roll)
    quad = [(cx + (x - cx) * z, cy + (y - cy) * z) for x, y in quad]
    quad = [rot(p, cx, cy, roll) for p in quad]

    corners = [(0, 0), (W, 0), (W, H), (0, H)]
    c = solve_coeffs(quad, corners)
    out = im.transform((W, H), Image.PERSPECTIVE, c, Image.BICUBIC)
    out.save(out_path, quality=95)
    print(f"{out_path} top={top_y} bot={bot_y} pitch={pitch} roll={roll} zoom={z:.3f}")


if __name__ == "__main__":
    main()
