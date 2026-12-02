#!/usr/bin/env python
"""把生成图的影调与色偏往参考图上拉，压掉「糖果粉 / 过亮 / 过锐」的 AI 味。

做法（全部确定性，可复现）：
  1. LAB 空间逐通道均值-标准差匹配（Reinhard 迁移）：对齐亮度重心、对比幅度、色偏
  2. 高光压回（原图高光占比低得多，生成图整体飘在高调）
  3. 轻微高斯软化 + 细颗粒，去掉数码过锐的塑料感
  4. 可选的轻微 RGB 色差，模拟镜头/扫描

不动构图、不动人物，只改影调与色彩分布。

用法：
    python workflows/style_match.py --src 生成图.png --ref 参考图.jpg --dst 输出.png
    python workflows/style_match.py --src out.png --ref ref.jpg --dst out2.png --strength 0.7
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


def lab_stats(arr):
    """arr: float32 RGB in [0,1] -> 每通道均值/标准差"""
    im = Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8), "RGB")
    lab = np.asarray(im.convert("LAB")).astype(np.float32) / 255.0
    return lab, lab.reshape(-1, 3).mean(0), lab.reshape(-1, 3).std(0)


def reinhard(src_rgb, ref_rgb, strength=1.0, ab_shift_limit=10.0):
    """L 通道做完整均值-方差匹配（对齐亮度重心与对比）；
    a/b 只做均值平移（对齐色偏），不碰方差——否则色偏会被放大成爆饱和。
    ab_shift_limit 是 a/b 平移的上限（LAB 0~255 单位），防止把冷色硬拉成暖色。"""
    src_lab, sm, ss = lab_stats(src_rgb)
    _, rm, rs = lab_stats(ref_rgb)

    out = src_lab.copy()
    # L：全量匹配
    out[:, :, 0] = (src_lab[:, :, 0] - sm[0]) / max(ss[0], 1e-4) * rs[0] + rm[0]
    # a/b：只平移均值，且限幅（lab_stats 已归一化到 0~1，limit 同样按比例换算）
    lim = ab_shift_limit / 255.0
    for c in (1, 2):
        shift = np.clip(rm[c] - sm[c], -lim, lim)
        out[:, :, c] = src_lab[:, :, c] + shift

    out = np.clip(out, 0, 1)
    if strength < 1.0:
        out = src_lab * (1 - strength) + out * strength
    im = Image.fromarray((out * 255).astype(np.uint8), "LAB").convert("RGB")
    return np.asarray(im).astype(np.float32) / 255.0


def match_size(src, ref):
    """参考图缩放到与生成图同尺寸后再统计，避免分辨率影响分布"""
    if src.shape[:2] == ref.shape[:2]:
        return ref
    h, w = src.shape[:2]
    im = Image.fromarray((ref * 255).astype(np.uint8)).resize((w, h), Image.LANCZOS)
    return np.asarray(im).astype(np.float32) / 255.0


def sat_match(src, ref, lo=0.55, hi=1.15):
    """按参考图的平均饱和度缩放整体 S。
    LAB 的 L 一压暗，HSV 的 S=(max-min)/max 会跟着升高，必须拉回来，
    否则「压暗 → 变艳」会越调越脏。倍数限幅，避免把画面洗成灰。"""
    def ms(a):
        im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
        return np.asarray(im.convert("HSV")).astype(np.float32)[:, :, 1].mean()

    k = np.clip(ms(ref) / max(ms(src), 1e-3), lo, hi)
    im = Image.fromarray((np.clip(src, 0, 1) * 255).astype(np.uint8)).convert("HSV")
    hsv = np.asarray(im).astype(np.float32)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1] * k, 0, 255)
    out = Image.fromarray(hsv.astype(np.uint8), "HSV").convert("RGB")
    return np.asarray(out).astype(np.float32) / 255.0


def film(src, grain=3.0, soft=0.45, ca=0.6):
    im = Image.fromarray((np.clip(src, 0, 1) * 255).astype(np.uint8))
    if soft > 0:
        im = im.filter(ImageFilter.GaussianBlur(soft))
    a = np.asarray(im).astype(np.float32)
    if ca > 0:
        # 通道各偏移一点点，红蓝对向拉伸，模拟镜头的横向色差
        r = np.roll(a[:, :, 0], 1, axis=1)
        b = np.roll(a[:, :, 2], -1, axis=1)
        a[:, :, 0] = a[:, :, 0] * (1 - ca * 0.15) + r * (ca * 0.15)
        a[:, :, 2] = a[:, :, 2] * (1 - ca * 0.15) + b * (ca * 0.15)
    if grain > 0:
        rng = np.random.default_rng(7)  # 固定种子，保证可复现
        a = a + rng.normal(0, grain, a.shape)
    return np.clip(a, 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="待处理的生成图")
    ap.add_argument("--ref", required=True, help="参考图（取它的影调/色偏）")
    ap.add_argument("--dst", required=True, help="输出路径")
    ap.add_argument("--strength", type=float, default=1.0, help="迁移强度 0~1，默认 1")
    ap.add_argument("--grain", type=float, default=1.5, help="颗粒强度，0 关闭")
    ap.add_argument("--soft", type=float, default=0.45, help="软化半径，0 关闭")
    args = ap.parse_args()

    src = np.asarray(Image.open(args.src).convert("RGB")).astype(np.float32) / 255.0
    ref = np.asarray(Image.open(args.ref).convert("RGB")).astype(np.float32) / 255.0
    ref = match_size(src, ref)

    out = reinhard(src, ref, args.strength)
    out = sat_match(out, ref)
    img = film(out, grain=args.grain, soft=args.soft)

    Path(args.dst).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img).save(args.dst)

    def stat(a, lbl):
        a8 = (np.clip(a, 0, 1) * 255).astype(np.uint8)
        g = np.asarray(Image.fromarray(a8).convert("L")).astype(np.float32)
        sat = np.asarray(Image.fromarray(a8).convert("HSV")).astype(np.float32)[:, :, 1].mean()
        e = np.asarray(Image.fromarray(a8).filter(ImageFilter.FIND_EDGES)
                       .convert("L")).astype(np.float32).mean()
        print(f"  {lbl:10s} 亮度={g.mean():5.1f}  饱和={sat:5.1f}  边缘={e:5.1f}")

    print(f"strength={args.strength} grain={args.grain} soft={args.soft}")
    stat(ref, "REF")
    stat(src, "SRC")
    stat(img.astype(np.float32) / 255.0, "OUT")
    print(f"输出 {args.dst}")


if __name__ == "__main__":
    main()
