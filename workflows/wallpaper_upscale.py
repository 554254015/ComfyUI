#!/usr/bin/env python
"""动态壁纸超分：把 Agnes 输出的 704x1280 用 ESRGAN 放大，再高质量下采样到目标分辨率。

为什么先 4x 再降下来：源只有 704x1280，直接拉到 1080x1920 是纯插值，没有真实细节。
先让模型把细节补出来（2816x5120），再用 LANCZOS 降采样到 1080x1920，
等于 2.6 倍超采样，锐度比直接插值高一个档次。

显存实测：4x / tile=384 时峰值约 1.3GB，4GB 卡余量充足。
注意别开 FP16——ESRGAN 老架构半精度会输出 nan，而且反而更慢。

用法：
    python workflows/wallpaper_upscale.py --video x.mp4              # 单条
    python workflows/wallpaper_upscale.py --all                      # 全部成片
    python workflows/wallpaper_upscale.py --all --model 4x-UltraSharp.pth
    python workflows/wallpaper_upscale.py --all --tile 512           # 一般不改，384 最快
    python workflows/wallpaper_upscale.py --all --keep-size          # 不做下采样，保留 4x 尺寸
"""

import argparse
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

ROOT = Path(r"D:\space\ComfyUI")
WALLPAPER_DIR = ROOT / "output" / "wallpaper"
MODEL_DIR = ROOT / "models" / "upscale_models"
UPSCALED_DIR = WALLPAPER_DIR / "upscaled"
FFMPEG = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe")
FFPROBE = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffprobe.exe")

DEFAULT_MODEL = "RealESRGAN_x4plus_anime_6B.pth"
TILE = 384        # 实测最优点：再大反而变慢（GTX 1650 Ti）
OVERLAP = 16
TARGET = (1080, 1920)


def probe(path):
    out = subprocess.run(
        [str(FFPROBE), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,nb_frames:format=duration",
         "-of", "default=noprint_wrappers=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    info = dict(line.split("=", 1) for line in out.stdout.strip().splitlines())
    num, _, den = info.get("r_frame_rate", "24/1").partition("/")
    fps = float(num) / float(den or 1)
    frames = int(info.get("nb_frames") or 0)
    if not frames:
        frames = round(float(info.get("duration") or 0) * fps)
    return int(info["width"]), int(info["height"]), fps, frames


def is_complete(path):
    """ffmpeg 边算边写，中途被杀的输出只剩几十字节的 ftyp 头、没有 moov atom。
    用 ffprobe 能否读出帧数判断完整性，避免残片被当成「已完成」永久跳过。"""
    try:
        return probe(path)[3] > 0
    except Exception:
        return False


def read_frames(path, w, h):
    proc = subprocess.Popen(
        [str(FFMPEG), "-v", "error", "-i", str(path),
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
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


def open_writer(dst, w, h, fps, crf):
    return subprocess.Popen(
        [str(FFMPEG), "-y", "-v", "error",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
         "-i", "-",
         "-an",
         "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
         "-pix_fmt", "yuv420p", str(dst)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)


def upscale_frame(model, frame_rgb, scale, tile, overlap):
    """分块推理后拼回整帧，返回 PIL 图。"""
    h, w = frame_rgb.shape[:2]
    t = torch.from_numpy(frame_rgb.astype(np.float32) / 255.0)
    t = t.permute(2, 0, 1).unsqueeze(0).cuda()
    out = torch.zeros((1, 3, h * scale, w * scale), device="cuda", dtype=torch.float32)

    step = tile - overlap
    for y in range(0, h, step):
        for x in range(0, w, step):
            y2, x2 = min(y + tile, h), min(x + tile, w)
            with torch.no_grad():
                pred = model(t[:, :, y:y2, x:x2])
            out[:, :, y * scale:y * scale + (y2 - y) * scale,
                     x * scale:x * scale + (x2 - x) * scale] = pred

    arr = out.squeeze(0).clamp(0, 1).mul(255).byte()
    arr = arr.permute(1, 2, 0).contiguous().cpu().numpy()
    return Image.fromarray(arr, mode="RGB")


def process(src, dst, model, tile, overlap, target, crf):
    import spandrel

    w, h, fps, total_frames = probe(src)
    net = spandrel.ModelLoader().load_from_file(str(model)).cuda().eval()
    scale = int(net.scale)
    print(f"  源 {w}x{h} @{fps:.2f}fps → {Path(model).name} x{scale}", flush=True)
    out_w, out_h = (w * scale, h * scale) if not target else target
    writer = open_writer(dst, out_w, out_h, fps, crf)

    total = 0
    t0 = time.time()
    try:
        for i, frame in enumerate(read_frames(src, w, h)):
            big = upscale_frame(net, frame, scale, tile, overlap)
            final = big.resize(target, Image.Resampling.LANCZOS) if target else big
            writer.stdin.write(final.tobytes())
            total += 1
            if total % 10 == 0:
                el = time.time() - t0
                eta = el / total * max(total_frames - total, 0)
                print(f"    {total} 帧  已用 {el / 60:.1f}分  预计剩余 {eta / 60:.1f}分",
                      flush=True)
    finally:
        writer.stdin.close()
    err = writer.stderr.read().decode("utf-8", "ignore")
    if writer.wait() != 0:
        raise RuntimeError(f"ffmpeg 失败：{err[-500:]}")

    del net
    torch.cuda.empty_cache()
    cost = time.time() - t0
    print(f"  完成 {total} 帧  耗时 {cost / 60:.1f} 分钟  → {dst.name} "
          f"({dst.stat().st_size / 1024 / 1024:.1f} MB)", flush=True)
    return total, cost


def main():
    parser = argparse.ArgumentParser(description="动态壁纸超分")
    parser.add_argument("--video", help="指定单个视频")
    parser.add_argument("--all", action="store_true", help="处理 output/wallpaper/ 下所有成片")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="models/upscale_models/ 下的模型")
    parser.add_argument("--tile", type=int, default=TILE)
    parser.add_argument("--overlap", type=int, default=OVERLAP)
    parser.add_argument("--target", default="1080x1920",
                        help="输出分辨率，默认 1080x1920；配合 --keep-size 可忽略")
    parser.add_argument("--keep-size", action="store_true", help="不下采样，保留模型放大后的尺寸")
    parser.add_argument("--crf", type=int, default=18, help="H.264 质量，默认 18")
    parser.add_argument("--outdir", default=str(UPSCALED_DIR))
    args = parser.parse_args()

    if args.video:
        targets = [Path(args.video)]
    elif args.all:
        targets = sorted(WALLPAPER_DIR.glob("*_wallpaper.mp4"))
    else:
        parser.error("需要 --video 或 --all")

    model_path = Path(args.model)
    if not model_path.is_absolute():
        model_path = MODEL_DIR / model_path
    if not model_path.exists():
        print(f"模型不存在：{model_path}")
        return 1

    target = None if args.keep_size else tuple(int(v) for v in args.target.split("x"))

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    print(f"待处理 {len(targets)} 条，输出目录 {outdir}")
    print(f"目标分辨率 {target or '保持放大后尺寸'}   tile={args.tile}", flush=True)

    frames_total = 0
    cost_total = 0.0
    for idx, src in enumerate(targets, 1):
        dst = outdir / src.name
        if dst.exists():
            if is_complete(dst):
                print(f"[{idx}/{len(targets)}] {src.name} 已完成，跳过", flush=True)
                continue
            print(f"[{idx}/{len(targets)}] {src.name} 残留 {dst.stat().st_size} 字节的残片，重跑", flush=True)
            dst.unlink()
        print(f"\n[{idx}/{len(targets)}] {src.name}", flush=True)
        try:
            n, c = process(src, dst, model_path, args.tile, args.overlap,
                           target, args.crf)
            frames_total += n
            cost_total += c
        except Exception as exc:
            print(f"  失败：{exc}", flush=True)

    print(f"\n共处理 {frames_total} 帧，耗时 {cost_total / 60:.1f} 分钟")
    print(f"输出目录：{outdir}")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    raise SystemExit(main())
