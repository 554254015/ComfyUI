#!/usr/bin/env python
"""给 GPT Image 2 的图「洗脏」：按分位数重映射色阶 + 补饱和度。

GPT Image 2 出图暗部 P1 高达 0.34（整张图没有纯黑），画面被整体抬起，
看着蒙雾、发灰；饱和度也只有 0.10（不到游戏原图 0.336 的三分之一）。
本脚本把黑位压回去、补齐饱和度 —— **画风不变，只改影调**。

实测（短边 768 口径）：

| | 对比度 | 饱和度 | 暗部P1 |
|---|---|---|---|
| 原图 | 0.1623 | 0.0997 | 0.3610 |
| 处理后 | 0.2479 | 0.2460 | 0.0392 |

用法：
    python workflows/image_tone_fix.py --src <图或目录> --dst <输出目录>
    python workflows/image_tone_fix.py --src a.png --dst out --black 1.0 --sat 1.5
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance

EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def stretch(arr, black, white):
    """按分位数把色阶拉满。"""
    lo = np.percentile(arr, black)
    hi = np.percentile(arr, white)
    if hi - lo < 1e-3:
        return arr
    return np.clip((arr - lo) / (hi - lo), 0, 1)


def match_mean(arr, target):
    """用 gamma 把亮度均值拉回 target。gamma 只动中间调，纯黑保持不动。

    压黑位会把整体亮度一起带下去（实测均值 0.728 -> 0.651，肉眼就是「变暗了」），
    所以压完必须补回来。
    """
    if arr.mean() < 1e-6 or target <= 0:
        return arr
    lo, hi = 0.2, 4.0
    for _ in range(24):
        g = (lo + hi) / 2
        if (arr ** g).mean() < target:
            hi = g
        else:
            lo = g
    return arr ** ((lo + hi) / 2)


def fix(im, black, white, sat, contrast, luma_only, keep_luma):
    """压黑位。luma_only 时只动亮度通道 —— RGB 直接拉伸会连色彩一起拉浓（实测饱和度 +68%）。"""
    target = (np.asarray(im.convert("L"), dtype=np.float32) / 255.0).mean()

    if luma_only:
        y, cb, cr = im.convert("YCbCr").split()
        arr = stretch(np.asarray(y, dtype=np.float32) / 255.0, black, white)
        if keep_luma:
            arr = match_mean(arr, target)
        y = Image.fromarray((arr * 255 + 0.5).astype("uint8"))
        out = Image.merge("YCbCr", (y, cb, cr)).convert("RGB")
    else:
        arr = stretch(np.asarray(im, dtype=np.float32) / 255.0, black, white)
        if keep_luma:
            arr = match_mean(arr, target)
        out = Image.fromarray((arr * 255 + 0.5).astype("uint8"))
    if sat != 1.0:
        out = ImageEnhance.Color(out).enhance(sat)
    return ImageEnhance.Contrast(out).enhance(contrast)


def main():
    ap = argparse.ArgumentParser(description="给 GPT Image 2 的图洗脏")
    ap.add_argument("--src", required=True, help="图片文件或目录")
    ap.add_argument("--dst", required=True, help="输出目录")
    ap.add_argument("--black", type=float, default=0.5, help="黑位分位数 %%，默认 0.5")
    ap.add_argument("--white", type=float, default=99.5, help="白位分位数 %%，默认 99.5")
    ap.add_argument("--sat", type=float, default=1.0, help="饱和度倍数，默认 1.0（不动）")
    ap.add_argument("--contrast", type=float, default=1.0, help="对比度倍数，默认 1.0（不动）")
    ap.add_argument("--luma-only", action="store_true",
                    help="只拉伸亮度通道、色度原样保留 —— 压黑但不改色调，推荐")
    ap.add_argument("--keep-luma", action=argparse.BooleanOptionalAction, default=True,
                    help="压完黑位后把亮度均值补回原值，默认开启；关掉画面会整体变暗")
    args = ap.parse_args()

    src = Path(args.src)
    files = sorted(p for p in ([src] if src.is_file() else src.iterdir())
                   if p.suffix.lower() in EXTS)
    if not files:
        raise SystemExit(f"没找到图片：{src}")

    dst = Path(args.dst)
    dst.mkdir(parents=True, exist_ok=True)
    done = 0
    for p in files:
        out = dst / p.name
        if out.exists():
            print(f"  跳过（已存在）{out.name}")
            continue
        im = Image.open(p).convert("RGB")
        fix(im, args.black, args.white, args.sat, args.contrast,
            args.luma_only, args.keep_luma).save(out)
        print(f"  {p.name}")
        done += 1

    print(f"\n处理 {done} 张，共 {len(files)} 张 -> {dst}")


if __name__ == "__main__":
    main()
