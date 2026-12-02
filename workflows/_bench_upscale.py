#!/usr/bin/env python
"""超分方案测速：对比 torch(spandrel) 与 ncnn-vulkan 在 4GB 卡上的可行性。

用法：
    python workflows/_bench_upscale.py
"""

import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(r"D:\space\ComfyUI")
FFMPEG = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe")
MODEL_DIR = ROOT / "models" / "upscale_models"
FRAME = ROOT / "output" / "_bench_frame.png"


def extract_frame(video, out_path):
    """抽一帧。注意：中文路径必须用 Python subprocess 传，bash 会破坏编码。"""
    subprocess.run([str(FFMPEG), "-y", "-v", "error", "-i", str(video),
                    "-frames:v", "1", str(out_path)], check=True)


def tile_upscale(model, img, scale, tile=256, overlap=16):
    """分块推理，避免 4GB 显存 OOM。"""
    w, h = img.size
    arr = np.asarray(img.convert("RGB")).astype(np.float32) / 255.0
    tensor = torch.from_numpy(arr).permute(2, 0, 1).unsqueeze(0).cuda()
    out_h, out_w = h * scale, w * scale
    out = torch.zeros((1, 3, out_h, out_w), device="cuda")

    step = tile - overlap
    for y in range(0, h, step):
        for x in range(0, w, step):
            y2, x2 = min(y + tile, h), min(x + tile, w)
            chunk = tensor[:, :, y:y2, x:x2]
            with torch.no_grad():
                pred = model(chunk)
            py, px = y * scale, x * scale
            out[:, :, py:py + (y2 - y) * scale, px:px + (x2 - x) * scale] = pred
    return out


def bench_torch(model_path, frame, scale, tile=256):
    import spandrel

    print(f"\n=== torch: {model_path.name} ===")
    t0 = time.time()
    model = spandrel.ModelLoader().load_from_file(str(model_path))
    load = time.time() - t0
    model.cuda().eval()
    print(f"  加载 {load:.1f}s   scale={model.scale}")

    torch.cuda.reset_peak_memory_stats()
    try:
        t0 = time.time()
        out = tile_upscale(model, frame, scale, tile=tile)
        torch.cuda.synchronize()
        cost = time.time() - t0
        peak = torch.cuda.max_memory_allocated() / 1024 ** 3
        print(f"  单帧 {frame.size} → {tuple(out.shape[2:][::-1])}")
        print(f"  耗时 {cost:.2f}s   峰值显存 {peak:.2f} GB   (tile={tile})")
        print(f"  推算 107 帧 ≈ {cost * 107 / 60:.1f} 分钟/条，11 条 ≈ {cost * 107 * 11 / 3600:.1f} 小时")
    except RuntimeError as exc:
        print(f"  失败：{str(exc)[:200]}")
    finally:
        del model
        torch.cuda.empty_cache()


def bench_ncnn(exe, frame, model_name, scale):
    print(f"\n=== ncnn-vulkan: {model_name} ===")
    out_path = ROOT / "output" / "_bench_ncnn.png"
    tmp_in = ROOT / "output" / "_bench_ncnn_in.png"
    frame.save(tmp_in)
    cmd = [str(exe), "-i", str(tmp_in), "-o", str(out_path),
           "-n", model_name, "-s", str(scale), "-f", "png"]
    t0 = time.time()
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        cost = time.time() - t0
        print(f"  返回码 {res.returncode}  耗时 {cost:.2f}s")
        if res.returncode != 0:
            print(f"  stderr: {res.stderr[-500:]}")
        else:
            print(f"  输出 {out_path.stat().st_size / 1024:.0f} KB")
            print(f"  推算 107 帧 ≈ {cost * 107 / 60:.1f} 分钟/条，11 条 ≈ {cost * 107 * 11 / 3600:.1f} 小时")
        print(f"  stdout: {res.stdout[-300:]}")
    except FileNotFoundError:
        print(f"  未找到可执行文件：{exe}")


def main():
    videos = sorted((ROOT / "output" / "wallpaper").glob("*_wallpaper.mp4"))
    if not videos:
        print("output/wallpaper/ 下没有成片")
        return
    # 中文名的成片在 bash 下会踩编码坑，取第一个能稳定读取的
    video = videos[0]
    if not FRAME.exists():
        extract_frame(video, FRAME)
    frame = Image.open(FRAME)
    print(f"测试帧 {frame.size}  来源 {video.name}")

    # torch 方案：用已有的两个模型
    for name in ("RealESRGAN_x4plus_anime_6B.pth", "4x-UltraSharp.pth"):
        p = MODEL_DIR / name
        if p.exists():
            bench_torch(p, frame, scale=4)

    # ncnn 方案
    exe = Path(r"E:\dev\realesrgan\realesrgan-ncnn-vulkan.exe")
    if exe.exists():
        for m in ("realesr-animevideov3", "realesrgan-x4plus-anime"):
            bench_ncnn(exe, frame, m, 4)
    else:
        print(f"\nncnn 可执行文件尚未就绪：{exe}")


if __name__ == "__main__":
    main()
