#!/usr/bin/env python
"""壁纸视频「日夜漂移」时间曲线分析。

不看图也能判断有没有「白天→晚上→白天」：把视频按时间均匀抽帧，
逐帧算各分区的亮度与色温，画成曲线。关键帧模式下第 0 帧等于输入原图，
所以拿每一帧跟第 0 帧比，中途亮度先降后升就是日夜漂移。

用法：
    python workflows/wallpaper_timeline.py                # 分析 output/wallpaper/ 下所有成片
    python workflows/wallpaper_timeline.py --video x.mp4
    python workflows/wallpaper_timeline.py --samples 17   # 抽帧数量
"""

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(r"D:\space\ComfyUI")
SOURCE_DIR = Path(r"E:\doc\Picture\壁纸\GPTImage2\重绘超分后的图片")
WALLPAPER_DIR = ROOT / "output" / "wallpaper"
TMP_DIR = ROOT / "output" / "_timeline_frames"
FFMPEG = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe")
FFPROBE = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffprobe.exe")
THUMB = (270, 480)

REGIONS = {"bg_top": (0.00, 0.25), "subject": (0.25, 0.75), "bg_bottom": (0.75, 1.00)}

# 亮度摆幅超过这个值就认为画面发生了整体明暗变化
SWING_WARN = 1.15
SWING_BAD = 1.35

BAR = " .:-=+*#%@"


def video_duration(video_path):
    out = subprocess.run(
        [str(FFPROBE), "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def crop_region(img, top, bottom):
    w, h = img.size
    return img.crop((0, int(h * top), w, int(h * bottom)))


def region_stats(img):
    """每个分区的 (亮度, 色温代理 R-B, 饱和度)。"""
    out = {}
    for name, (top, bottom) in REGIONS.items():
        arr = np.asarray(crop_region(img, top, bottom).convert("RGB")).astype(np.float32)
        lum = float(arr.mean())
        # 夜景偏蓝：R-B 下降。日景偏暖：R-B 上升
        warm = float(arr[:, :, 0].mean() - arr[:, :, 2].mean())
        hsv = np.asarray(crop_region(img, top, bottom).convert("HSV")).astype(np.float32)
        out[name] = {"lum": lum, "warm": warm, "sat": float(hsv[:, :, 1].mean())}
    return out


def extract_frames(video_path, dur, samples):
    """按 fps 重采样一次抽出全部帧，返回 [(位置比例, 图片)]。

    逐帧 -ss 会在文件尾抽不到帧，改成单次解码再按 fps 重采样，帧数稳定。
    """
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    stem = "".join(c if c not in '\\/:*?"<>| ' else "_" for c in Path(video_path).stem)
    pattern = TMP_DIR / f"{stem}_%03d.png"

    # (samples-1)/dur 保证首帧在 0、末帧落在 dur 附近，共 samples 帧
    rate = (samples - 1) / max(dur, 0.1)
    subprocess.run(
        [str(FFMPEG), "-y", "-i", str(video_path),
         "-vf", f"fps={rate:.6f}", "-frames:v", str(samples),
         str(pattern)],
        check=True, capture_output=True,
    )

    frames = []
    for i in range(1, samples + 1):
        path = TMP_DIR / f"{stem}_{i:03d}.png"
        if not path.exists():
            break
        img = Image.open(path).convert("RGB")
        img.thumbnail(THUMB, Image.Resampling.LANCZOS)
        frames.append(((i - 1) / (samples - 1), img))
    return frames


def sparkline(values):
    """把一串数值画成 ASCII 柱状行，全部按自身最小值归一化。"""
    lo, hi = min(values), max(values)
    if hi - lo < 1e-6:
        return "".join(BAR[0] for _ in values)
    return "".join(BAR[min(int((v - lo) / (hi - lo) * (len(BAR) - 1)), len(BAR) - 1)] for v in values)


def analyze(video_path, samples):
    dur = video_duration(video_path)
    frames = extract_frames(video_path, dur, samples)
    series = [region_stats(img) for _, img in frames]

    base = series[0]
    curves = {}
    for name in REGIONS:
        lum = np.array([s[name]["lum"] for s in series])
        warm = np.array([s[name]["warm"] for s in series])
        rel = lum / max(lum[0], 1e-6)
        curves[name] = {
            "lum": lum,
            "rel": rel,
            "warm": warm,
            "d_warm": warm - warm[0],
        }

    verdicts = []
    for name in REGIONS:
        rel = curves[name]["rel"]
        swing = float(rel.max() / max(rel.min(), 1e-6))
        dip_at, peak_at = int(rel.argmin()), int(rel.argmax())
        at_edge = dip_at in (0, len(rel) - 1) and peak_at in (0, len(rel) - 1)
        if swing >= SWING_BAD and not at_edge:
            level = "严重"
        elif swing >= SWING_WARN and not at_edge:
            level = "轻微"
        else:
            level = "无"
        verdicts.append((name, swing, dip_at, peak_at, level))

    return dur, curves, verdicts, base


def print_report(video_path, samples):
    dur, curves, verdicts, base = analyze(video_path, samples)

    print("=" * 78)
    print(f"{Path(video_path).name}   时长 {dur:.2f}s   抽帧 {samples}")
    print("=" * 78)
    print(f"{'区域':<10}{'亮度摆幅':>9}{'最暗@':>8}{'最亮@':>8}   {'判定':<6} 亮度曲线（相对第0帧）")
    for name, swing, dip_at, peak_at, level in verdicts:
        rel = curves[name]["rel"]
        pos_dip = dip_at / (samples - 1)
        pos_peak = peak_at / (samples - 1)
        print(f"{name:<10}{swing:>8.2f}x{pos_dip:>7.0%}{pos_peak:>7.0%}   {level:<6} "
              f"{sparkline(list(rel))}")
        print(f"{'':<10}{'':>9}{'':>8}{'':>8}   {'':<6} "
              + " ".join(f"{v:.2f}" for v in rel[:: max(1, samples // 8)]))

    print(f"\n色温(R-B)相对第0帧的变化，负数=偏蓝/变夜，正数=偏暖/变亮：")
    for name in REGIONS:
        d = curves[name]["d_warm"]
        print(f"  {name:<10} {sparkline(list(d + abs(d.min())))}   "
              f"范围 {d.min():+.1f} ~ {d.max():+.1f}")

    worst = max(verdicts, key=lambda v: v[1])
    print(f"\n结论：{worst[4]} 日夜/明暗漂移（摆幅 {worst[1]:.2f}x，出现在 {worst[0]}）")
    return worst[4]


def main():
    parser = argparse.ArgumentParser(description="壁纸视频日夜漂移时间曲线分析")
    parser.add_argument("--video", help="指定单个视频")
    parser.add_argument("--videos", default=str(WALLPAPER_DIR))
    parser.add_argument("--samples", type=int, default=13, help="抽帧数量")
    args = parser.parse_args()

    if args.video:
        targets = [Path(args.video)]
    else:
        targets = sorted(Path(args.videos).glob("*_wallpaper.mp4"))

    if not targets:
        print("没有找到成片")
        return 1

    worst_level = {"无": 0, "轻微": 1, "严重": 2}
    top = 0
    for video in targets:
        level = print_report(video, args.samples)
        top = max(top, worst_level[level])
        print()

    label = {0: "全部无日夜漂移", 1: "存在轻微漂移", 2: "存在严重漂移"}
    print("=" * 78)
    print(f"汇总：{len(targets)} 个成片，{label[top]}")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    raise SystemExit(main())
