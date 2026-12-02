#!/usr/bin/env python
"""验证壁纸视频是否保持原图：分区域检测背景变化、服装变化、画面变黑。

把画面纵向切成三段分别比对：
  bg_top    0~25%   上方背景（天空/环境）
  subject   25~75%  主体（人物/服装）
  bg_bottom 75~100% 下方背景

每段算三个指标：亮度比、HSV 色调相关性、dHash 结构差异。
同时生成 2x3 对比网格供肉眼确认。

用法：
    python workflows/verify_wallpaper.py                 # 验证 output/wallpaper/ 下所有成片
    python workflows/verify_wallpaper.py --video x.mp4
    python workflows/verify_wallpaper.py --strict        # 用更严的阈值
"""

import argparse
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(r"D:\space\ComfyUI")
SOURCE_DIR = Path(r"E:\doc\Picture\壁纸\GPTImage2\重绘超分后的图片")
WALLPAPER_DIR = ROOT / "output" / "wallpaper"
COMPARE_DIR = WALLPAPER_DIR / "_verify"
FFMPEG = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe")
FFPROBE = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffprobe.exe")
FONT_PATH = Path(r"C:\Windows\Fonts\msyh.ttc")
THUMB = (300, 533)

REGIONS = {"bg_top": (0.00, 0.25), "subject": (0.25, 0.75), "bg_bottom": (0.75, 1.00)}

# 阈值：亮度比下限、色调相关下限、dHash 上限
THRESHOLDS = {
    "normal": {"brightness": 0.80, "corr": 0.80, "dhash": 16},
    "strict": {"brightness": 0.90, "corr": 0.90, "dhash": 10},
}


def video_duration(video_path):
    out = subprocess.run(
        [str(FFPROBE), "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def dhash(img, size=9):
    gray = img.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    arr = np.array(gray)
    bits = (arr[:, 1:] > arr[:, :-1]).flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return val


def hamming(a, b):
    x = a ^ b
    dist = 0
    while x:
        dist += 1
        x &= x - 1
    return dist


def hue_hist(img, bins=16):
    h = np.array(img.convert("HSV"))[:, :, 0].flatten()
    hist = np.histogram(h, bins=bins, range=(0, 256))[0].astype(float)
    return hist / (hist.sum() or 1.0)


def brightness(img):
    return float(np.array(img.convert("L")).mean())


def crop_region(img, top, bottom):
    w, h = img.size
    return img.crop((0, int(h * top), w, int(h * bottom)))


def region_metrics(src, frame):
    """逐区域计算：亮度比、色调相关性、dHash。"""
    out = {}
    for name, (top, bottom) in REGIONS.items():
        a, b = crop_region(src, top, bottom), crop_region(frame, top, bottom)
        ha, hb = hue_hist(a), hue_hist(b)
        corr = float(np.corrcoef(ha, hb)[0, 1])
        la, lb = brightness(a), brightness(b)
        out[name] = {
            "corr": corr,
            "dhash": hamming(dhash(a), dhash(b)),
            "brightness": (lb / la) if la > 1 else 1.0,
        }
    return out


def extract_frame(video_path, seconds):
    tmp = ROOT / "output" / f"_verify_{Path(video_path).stem}_{seconds:.2f}.png"
    subprocess.run([
        str(FFMPEG), "-y", "-ss", str(seconds), "-i", str(video_path),
        "-vframes", "1", str(tmp),
    ], check=True, capture_output=True)
    return tmp


def make_grid(source_path, video_path):
    from PIL import ImageDraw, ImageFont

    dur = video_duration(video_path)
    src = Image.open(source_path).convert("RGB")
    src.thumbnail(THUMB, Image.Resampling.LANCZOS)

    positions = [0.0, 0.25, 0.5, 0.75, 0.95]
    cells = [(src, "source", "原图")]
    frames = []
    for pos in positions:
        frame = Image.open(extract_frame(video_path, dur * pos)).convert("RGB")
        frames.append((pos, frame))

    for pos, frame in frames:
        thumb = frame.copy()
        thumb.thumbnail(THUMB, Image.Resampling.LANCZOS)
        ratio = brightness(thumb) / max(brightness(src), 1)
        cells.append((thumb, "frame", f"t={pos:.0%} L={ratio:.2f}"))

    cols, rows = 3, 2
    W, H = THUMB
    pad = 8
    grid = Image.new("RGB", (cols * W + (cols + 1) * pad, rows * H + (rows + 1) * pad), (255, 255, 255))
    draw = ImageDraw.Draw(grid)
    try:
        font = ImageFont.truetype(str(FONT_PATH), 16)
    except Exception:
        font = ImageFont.load_default()
    for idx, (img, kind, label) in enumerate(cells):
        x = pad + (idx % cols) * (W + pad)
        y = pad + (idx // cols) * (H + pad)
        grid.paste(img, (x, y))
        draw.text((x + 6, y + 6), label,
                  fill=(0, 120, 255) if kind == "source" else (255, 0, 0), font=font)
    return grid


def worst_case(per_frame):
    """取各区域最差的一帧作为该视频的指标。"""
    worst = {}
    for name in REGIONS:
        entries = [f[name] for f in per_frame]
        worst[name] = {
            "corr": min(e["corr"] for e in entries),
            "dhash": max(e["dhash"] for e in entries),
            "brightness": min(e["brightness"] for e in entries),
        }
    return worst


def diagnose(worst, th):
    problems = []
    for name in ("bg_top", "bg_bottom"):
        m = worst[name]
        if m["brightness"] < th["brightness"]:
            problems.append(f"{name}变暗({m['brightness']:.2f})")
        if m["dhash"] > th["dhash"]:
            problems.append(f"{name}结构变化(dHash={m['dhash']})")
        if m["corr"] < th["corr"]:
            problems.append(f"{name}色调变化(corr={m['corr']:.2f})")
    sb = worst["subject"]
    if sb["corr"] < th["corr"]:
        problems.append(f"服装/主体变色(corr={sb['corr']:.2f})")
    if sb["dhash"] > th["dhash"]:
        problems.append(f"主体结构变化(dHash={sb['dhash']})")
    return problems


def main():
    parser = argparse.ArgumentParser(description="分区验证壁纸保真度")
    parser.add_argument("--source", default=str(SOURCE_DIR))
    parser.add_argument("--videos", default=str(WALLPAPER_DIR))
    parser.add_argument("--video", help="指定单个视频")
    parser.add_argument("--src-image", help="指定单个原图")
    parser.add_argument("--strict", action="store_true", help="更严格的阈值")
    parser.add_argument("--no-grid", action="store_true", help="不生成对比图")
    args = parser.parse_args()

    th = THRESHOLDS["strict" if args.strict else "normal"]

    if args.video:
        if not args.src_image:
            stem = Path(args.video).stem
            if stem.endswith("_wallpaper"):
                stem = stem[:-len("_wallpaper")]
            args.src_image = str(Path(args.source) / f"{stem}.png")
        pairs = [(Path(args.video), Path(args.src_image))]
    else:
        pairs = []
        for video in sorted(Path(args.videos).glob("*_wallpaper.mp4")):
            src = Path(args.source) / f"{video.stem[:-len('_wallpaper')]}.png"
            if src.exists():
                pairs.append((video, src))

    bad = []
    for video, src in pairs:
        dur = video_duration(video)
        s_img = Image.open(src).convert("RGB")
        s_img.thumbnail(THUMB, Image.Resampling.LANCZOS)

        per_frame = []
        for pos in (0.25, 0.5, 0.75):
            frame = Image.open(extract_frame(video, dur * pos)).convert("RGB")
            frame.thumbnail(THUMB, Image.Resampling.LANCZOS)
            per_frame.append(region_metrics(s_img, frame))

        worst = worst_case(per_frame)
        problems = diagnose(worst, th)
        status = "OK" if not problems else "NG"

        summary = "  ".join(
            f"{n}: L={worst[n]['brightness']:.2f} c={worst[n]['corr']:.2f} d={worst[n]['dhash']}"
            for n in REGIONS
        )
        print(f"[{status}] {video.name}")
        print(f"       {summary}")
        if problems:
            print(f"       问题: {', '.join(problems)}")
            bad.append(video.name)

        if not args.no_grid:
            grid = make_grid(src, video)
            COMPARE_DIR.mkdir(parents=True, exist_ok=True)
            grid.save(COMPARE_DIR / f"{video.stem}_compare.jpg", quality=90)

    print(f"\n不合格 {len(bad)}/{len(pairs)}")
    for name in bad:
        print(f"  - {name}")
    if not args.no_grid:
        print(f"对比图目录: {COMPARE_DIR}")
    return 1 if bad else 0


if __name__ == "__main__":
    try:
        __import__("sys").stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    raise SystemExit(main())
