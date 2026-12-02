#!/usr/bin/env python
"""量一下超分时的真实资源消耗：显存、系统内存、CPU。

用法：
    python workflows/_bench_resources.py --frames 8
"""

import argparse
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import psutil
import torch
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(r"D:\space\ComfyUI")
FFMPEG = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe")

import wallpaper_upscale as U


class Sampler:
    """后台采样 RSS，抓峰值。"""

    def __init__(self, proc, interval=0.2):
        self.proc = proc
        self.interval = interval
        self.peak = 0
        self._stop = threading.Event()
        self._t = None

    def __enter__(self):
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()
        return self

    def _run(self):
        while not self._stop.is_set():
            try:
                self.peak = max(self.peak, self.proc.memory_info().rss)
            except Exception:
                pass
            time.sleep(self.interval)

    def __exit__(self, *a):
        self._stop.set()
        self._t.join(timeout=2)


def mi(gb=False):
    v = psutil.Process().memory_info().rss
    return v / 1024 ** 3 if gb else v / 1024 ** 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=8)
    ap.add_argument("--model", default=U.DEFAULT_MODEL)
    ap.add_argument("--tile", type=int, default=U.TILE)
    args = ap.parse_args()

    src = sorted((ROOT / "output" / "wallpaper").glob("*_wallpaper.mp4"))[0]
    print(f"样本：{src.name}")
    print(f"模型：{args.model}   tile={args.tile}\n")

    proc = psutil.Process()
    print(f"{'阶段':<22}{'系统内存':>12}{'显存':>12}")
    print(f"{'启动后':<22}{mi():>10.0f} MB{'—':>12}")

    import spandrel
    t0 = time.time()
    net = spandrel.ModelLoader().load_from_file(
        str(U.MODEL_DIR / args.model)).cuda().eval()
    scale = int(net.scale)
    load_s = time.time() - t0
    print(f"{'加载模型后':<22}{mi():>10.0f} MB"
          f"{torch.cuda.memory_allocated() / 1024 ** 2:>9.0f} MB")

    w, h, fps = U.probe(src)
    print(f"  源 {w}x{h}，模型 x{scale}，加载耗时 {load_s:.1f}s\n")

    torch.cuda.reset_peak_memory_stats()
    cpu_before = proc.cpu_times()
    wall_before = time.time()

    frames = 0
    with Sampler(proc) as sampler:
        for frame in U.read_frames(src, w, h):
            big = U.upscale_frame(net, frame, scale, args.tile, U.OVERLAP)
            _ = big.resize(U.TARGET, Image.Resampling.LANCZOS)
            frames += 1
            if frames >= args.frames:
                break

    wall = time.time() - wall_before
    cpu_after = proc.cpu_times()
    cpu_used = (cpu_after.user - cpu_before.user) + (cpu_after.system - cpu_before.system)

    peak_gpu = torch.cuda.max_memory_allocated() / 1024 ** 3
    peak_gpu_reserved = torch.cuda.max_memory_reserved() / 1024 ** 3
    peak_rss = sampler.peak / 1024 ** 2

    print(f"{'处理中(峰值)':<22}{peak_rss:>10.0f} MB{peak_gpu * 1024:>9.0f} MB")
    print()
    print(f"处理 {frames} 帧，耗时 {wall:.1f}s → {wall / frames:.2f}s/帧")
    print(f"峰值系统内存      {peak_rss:.0f} MB")
    print(f"峰值显存(已分配)  {peak_gpu:.2f} GB")
    print(f"峰值显存(已预留)  {peak_gpu_reserved:.2f} GB")
    print(f"CPU 占用          {cpu_used / wall * 100:.0f}%（单进程，跨核累加）")
    print("磁盘临时文件      无（流式处理，不落盘）")

    total = 107 * 10
    print(f"\n推算 10 条（1070 帧）：{wall / frames * total / 3600:.1f} 小时")


if __name__ == "__main__":
    main()
