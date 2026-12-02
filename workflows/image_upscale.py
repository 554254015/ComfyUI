"""图片超分：把低分辨率壁纸放大到目标尺寸。

与 wallpaper_upscale.py 共用同一套分块推理逻辑（import 它的 upscale_frame），
区别只在输入输出：这里读静态图、写 PNG，不碰 ffmpeg。

用法：
    python workflows/image_upscale.py --src "E:/.../待超分壁纸" --dst "E:/.../重绘超分后的图片"
    python workflows/image_upscale.py --src ... --dst ... --model 4x-UltraSharp.pth
    python workflows/image_upscale.py --src ... --dst ... --keep-size   # 保留 4x 全尺寸
"""

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

Image.MAX_IMAGE_PIXELS = None

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import wallpaper_upscale as U  # noqa: E402  复用 upscale_frame / TILE / OVERLAP

MODEL_DIR = ROOT / "models" / "upscale_models"
DEFAULT_MODEL = "RealESRGAN_x4plus_anime_6B.pth"

# 与上一批素材保持一致：941x1672 → 2161x3840（同比例，不变形）
TARGET = (2161, 3840)
SUFFIX = "_4K_upscaled"
EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def list_images(src):
    return sorted(p for p in src.iterdir()
                  if p.is_file() and p.suffix.lower() in EXTS)


def process(src, dst, net, scale, tile, overlap, target):
    img = Image.open(src).convert("RGB")
    w, h = img.size
    t0 = time.time()
    big = U.upscale_frame(net, np.asarray(img), scale, tile, overlap)
    final = big.resize(target, Image.Resampling.LANCZOS) if target else big
    dst.parent.mkdir(parents=True, exist_ok=True)
    final.save(dst, optimize=True)
    cost = time.time() - t0
    mb = dst.stat().st_size / 1024 / 1024
    print(f"    {w}x{h} → {final.size[0]}x{final.size[1]}  "
          f"{mb:.1f}MB  {cost:.1f}s", flush=True)
    return cost


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="源图片目录")
    ap.add_argument("--dst", required=True, help="输出目录")
    ap.add_argument("--model", default=DEFAULT_MODEL, help="models/upscale_models/ 下的模型")
    ap.add_argument("--target", default=f"{TARGET[0]}x{TARGET[1]}",
                    help="输出尺寸，如 2161x3840")
    ap.add_argument("--keep-size", action="store_true", help="不下采样，保留 4x 后的全尺寸")
    ap.add_argument("--suffix", default=SUFFIX, help="输出文件名后缀")
    ap.add_argument("--tile", type=int, default=U.TILE)
    ap.add_argument("--overlap", type=int, default=U.OVERLAP)
    ap.add_argument("--force", action="store_true", help="已存在也重跑")
    args = ap.parse_args()

    src_dir, dst_dir = Path(args.src), Path(args.dst)
    if not src_dir.is_dir():
        raise SystemExit(f"源目录不存在：{src_dir}")
    dst_dir.mkdir(parents=True, exist_ok=True)

    target = None if args.keep_size else tuple(int(v) for v in args.target.split("x"))
    model_path = MODEL_DIR / args.model
    if not model_path.exists():
        raise SystemExit(f"模型不存在：{model_path}")

    images = list_images(src_dir)
    if not images:
        raise SystemExit(f"源目录没有图片：{src_dir}")

    # 后缀去重：源图若已带 _4K_upscaled 就不再叠一层
    todo = []
    for p in images:
        stem = p.stem
        if args.suffix and not stem.endswith(args.suffix):
            stem += args.suffix
        out = dst_dir / f"{stem}.png"
        if out.exists() and not args.force:
            print(f"  [skip] {p.name} → 已存在 {out.name}")
            continue
        todo.append((p, out))

    print(f"源目录 {src_dir}")
    print(f"输出目录 {dst_dir}")
    print(f"模型 {args.model}  tile={args.tile}  "
          f"{'保留全尺寸' if target is None else f'目标 {target[0]}x{target[1]}'}")
    print(f"待处理 {len(todo)} 张，跳过 {len(images) - len(todo)} 张\n")

    if not todo:
        return

    import spandrel
    net = spandrel.ModelLoader().load_from_file(str(model_path)).cuda().eval()
    scale = int(net.scale)

    done, failed, total_cost = 0, [], 0.0
    for i, (p, out) in enumerate(todo, 1):
        print(f"[{i}/{len(todo)}] {p.name[:52]}")
        try:
            total_cost += process(p, out, net, scale, args.tile, args.overlap, target)
            done += 1
        except Exception as exc:
            print(f"    失败：{type(exc).__name__}: {str(exc)[:160]}", flush=True)
            failed.append(p.name)
            torch.cuda.empty_cache()

    print(f"\n完成 {done} 张，失败 {len(failed)} 张，"
          f"总耗时 {total_cost / 60:.1f} 分钟，平均 {total_cost / max(done, 1):.1f}s/张")
    if failed:
        print("失败清单：")
        for n in failed:
            print("  ", n)


if __name__ == "__main__":
    main()
