#!/usr/bin/env python
"""消除动态壁纸的「白天变晚上」：时域亮度/色温稳定。

Agnes keyframe 模式把首尾帧钉死成输入原图，中间自由发挥，模型偏爱在中间
加一段电影感光影弧线，于是出现白天→变夜→回白天。本脚本把每一帧按横向条带
做逐通道增益，匹配回第 0 帧（= 原图），既压掉整体变暗，也把夜景的蓝偏拉回来。

逐通道增益而不是整帧亮度：夜景是 R 掉得比 B 多，只有分通道才能同时校正色温。
按条带而不是整帧：背景和人物变暗幅度不同，整帧增益会顾此失彼。
纯增益不混合像素，所以不会产生重影。

用法：
    python workflows/wallpaper_stabilize.py                    # 处理 output/wallpaper/ 下所有成片
    python workflows/wallpaper_stabilize.py --video x.mp4
    python workflows/wallpaper_stabilize.py --strength 0.8     # 只校正 80%
    python workflows/wallpaper_stabilize.py --report-only      # 只看摆幅，不写文件
"""

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(r"D:\space\ComfyUI")
WALLPAPER_DIR = ROOT / "output" / "wallpaper"
FFMPEG = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe")
FFPROBE = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffprobe.exe")

BANDS = 24           # 纵向条带数量
TIME_SMOOTH = 2      # 时间维平滑半径（帧）
GAIN_MIN = 0.60      # 增益下限，低于此不再压暗，避免噪声放大
GAIN_MAX = 1.80      # 增益上限
FPS_DEFAULT = 24


def probe(path):
    out = subprocess.run(
        [str(FFPROBE), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,nb_frames",
         "-of", "default=noprint_wrappers=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    info = {}
    for line in out.stdout.strip().splitlines():
        k, _, v = line.partition("=")
        info[k] = v
    num, _, den = info.get("r_frame_rate", "24/1").partition("/")
    fps = float(num) / float(den) if float(den or 1) else FPS_DEFAULT
    return int(info["width"]), int(info["height"]), fps


def read_frames(path, w, h):
    """生成器：逐帧吐出 (H, W, 3) 的 uint8 数组。"""
    cmd = [str(FFMPEG), "-v", "error", "-i", str(path),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        size = w * h * 3
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3)
    finally:
        proc.stdout.close()
        proc.wait()


def band_means(frame, bands):
    """每帧每个纵向条带的 RGB 均值，形状 (bands, 3)。"""
    h = frame.shape[0]
    edges = np.linspace(0, h, bands + 1).astype(int)
    out = np.empty((bands, 3), dtype=np.float64)
    for i in range(bands):
        top, bottom = edges[i], max(edges[i + 1], edges[i] + 1)
        out[i] = frame[top:bottom].reshape(-1, 3).mean(axis=0)
    return out


def smooth_time(gains, radius):
    """沿时间维做滑动平均，避免逐帧增益抖动造成闪烁。"""
    if radius <= 0:
        return gains
    n = gains.shape[0]
    kernel = np.ones(2 * radius + 1) / (2 * radius + 1)
    out = np.empty_like(gains)
    for b in range(gains.shape[1]):
        for c in range(gains.shape[2]):
            padded = np.pad(gains[:, b, c], radius, mode="edge")
            out[:, b, c] = np.convolve(padded, kernel, mode="valid")[:n]
    return out


def compute_gains(path, w, h, bands, strength, gain_max=GAIN_MAX):
    """第一遍：算出每帧每通道每通道的增益。返回 (gains, ref_means, frames_count)。"""
    all_means = []
    for frame in read_frames(path, w, h):
        all_means.append(band_means(frame, bands))
    if not all_means:
        raise RuntimeError("没有解出任何帧")

    means = np.stack(all_means)              # (T, bands, 3)
    ref = means[0]
    # 分母兜底：接近全黑的条带不参与，否则增益会爆掉
    safe = np.maximum(means, 8.0)
    gains = ref[None, :, :] / safe
    gains = np.clip(gains, GAIN_MIN, gain_max)
    # strength=0 → 不校正；=1 → 完全匹配回参考帧
    gains = 1.0 + (gains - 1.0) * strength
    gains = smooth_time(gains, TIME_SMOOTH)
    # 首尾帧本来就等于参考帧，强制增益为 1，保证循环点不跳
    gains[0] = 1.0
    gains[-1] = 1.0
    return gains, means


def apply_gains(gains, frame):
    """把 (bands,3) 的条带增益按行线性插值到全高，再逐像素相乘。"""
    h, w, _ = frame.shape
    bands = gains.shape[0]
    band_pos = (np.arange(bands) + 0.5) / bands * h
    row_pos = np.arange(h)
    interp = np.empty((h, 3), dtype=np.float32)
    for c in range(3):
        interp[:, c] = np.interp(row_pos, band_pos, gains[:, c])
    out = frame.astype(np.float32) * interp[:, None, :]
    return np.clip(out, 0, 255).astype(np.uint8)


def write_video(dst, w, h, fps, src_for_audio):
    """返回可写入 rawvideo 的 ffmpeg 进程。"""
    cmd = [
        str(FFMPEG), "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
        "-i", "-",
        "-i", str(src_for_audio),
        "-map", "0:v:0", "-map", "1:a:0?",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest",
        str(dst),
    ]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)


def swing(means):
    """亮度摆幅：最亮帧/最暗帧，跨条带取平均。"""
    lum = means.mean(axis=2).mean(axis=1)
    return float(lum.max() / max(lum.min(), 1e-6))


def stabilize(video_path, bands, strength, report_only, suffix="_stable",
              gain_max=GAIN_MAX):
    w, h, fps = probe(video_path)
    print(f"  {video_path.name}  {w}x{h} @{fps:.2f}fps")

    gains, means = compute_gains(video_path, w, h, bands, strength, gain_max)
    before = swing(means)

    if report_only:
        print(f"    摆幅 {before:.2f}x（未写文件）")
        return before, None

    dst = video_path.with_name(f"{video_path.stem}{suffix}.mp4")
    proc = write_video(dst, w, h, fps, video_path)
    try:
        for i, frame in enumerate(read_frames(video_path, w, h)):
            proc.stdin.write(apply_gains(gains[i], frame).tobytes())
    finally:
        proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", "ignore")
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg 失败：{err[-500:]}")

    _, means_after = compute_gains(dst, w, h, bands, strength, gain_max)
    after = swing(means_after)
    print(f"    摆幅 {before:.2f}x → {after:.2f}x   → {dst.name}")
    return before, after


def main():
    parser = argparse.ArgumentParser(description="消除动态壁纸的日夜漂移")
    parser.add_argument("--video", help="指定单个视频")
    parser.add_argument("--videos", default=str(WALLPAPER_DIR))
    parser.add_argument("--bands", type=int, default=BANDS, help="纵向条带数")
    parser.add_argument("--strength", type=float, default=1.0,
                        help="校正强度 0~1，1 表示完全匹配回第 0 帧")
    parser.add_argument("--suffix", default="_stable")
    parser.add_argument("--gain-max", type=float, default=GAIN_MAX,
                        help=f"增益上限，默认 {GAIN_MAX}。漂移严重的片子需要调高，"
                             f"代价是暗部噪声被放大")
    parser.add_argument("--report-only", action="store_true", help="只报告摆幅")
    args = parser.parse_args()

    if args.video:
        targets = [Path(args.video)]
    else:
        targets = sorted(p for p in Path(args.videos).glob("*_wallpaper.mp4")
                         if args.suffix not in p.stem)

    if not targets:
        print("没有找到成片")
        return 1

    print(f"处理 {len(targets)} 个成片，校正强度 {args.strength}")
    rows = []
    for video in targets:
        before, after = stabilize(video, args.bands, args.strength, args.report_only,
                                  args.suffix, args.gain_max)
        rows.append((video.name, before, after))

    if not args.report_only:
        print("\n汇总")
        for name, before, after in rows:
            print(f"  {name:<60} {before:.2f}x → {after:.2f}x")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    raise SystemExit(main())
