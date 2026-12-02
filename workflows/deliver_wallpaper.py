"""把 upscaled/ 下新出的 1080x1920 成片交付到用户的 E 盘壁纸目录。

沿用 0831 批的规范：
  1. ffprobe 校验 (1080, 1920, 107)，不对就不交付（防止搬坏文件进交付目录）
  2. copy（不是 move —— 源留在 upscaled/，出问题还能重来）
  3. MD5 比对，确认搬完整

用法：
    python workflows/deliver_wallpaper.py --dry-run
    python workflows/deliver_wallpaper.py
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSCALED = ROOT / "output" / "wallpaper" / "upscaled"
DELIVER_DIR = Path(r"E:\doc\Picture\壁纸\GPTImage2\动态壁纸")
FFPROBE = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffprobe.exe")

EXPECT = (1080, 1920, 107)

# 源名里的日期时间 "2026年9月2日 20_18_44" → 交付名 "动态壁纸_0902_201844"
PATTERN = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日\s+(\d{2})_(\d{2})_(\d{2})")


def probe(path):
    out = subprocess.run(
        [str(FFPROBE), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,nb_frames",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    st = json.loads(out.stdout)["streams"][0]
    return int(st["width"]), int(st["height"]), int(st["nb_frames"])


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def deliver_name(src):
    m = PATTERN.search(src.name)
    if not m:
        # 源图名是描述式（没有日期）时退回描述式命名：
        # 云端花庭的金发少女_4K_upscaled_wallpaper.mp4 → 动态壁纸_云端花庭的金发少女.mp4
        base = src.stem
        if base.endswith("_wallpaper"):
            base = base[: -len("_wallpaper")]
        if base.endswith("_4K_upscaled"):
            base = base[: -len("_4K_upscaled")]
        return f"动态壁纸_{base}.mp4" if base else None
    _, mo, d, hh, mm, ss = m.groups()
    return f"动态壁纸_{int(mo):02d}{int(d):02d}_{hh}{mm}{ss}.mp4"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--filter", default="9月2日", help="只交付文件名含该串的成片")
    ap.add_argument("--dest", default=str(DELIVER_DIR), help="交付目录")
    ap.add_argument("--frames", type=int, default=EXPECT[2], help="期望帧数")
    args = ap.parse_args()

    dest_dir = Path(args.dest)
    sources = sorted(p for p in UPSCALED.glob("*_wallpaper.mp4")
                     if args.filter in p.name)
    if not sources:
        print(f"upscaled/ 下没有匹配 {args.filter!r} 的成片")
        return 1

    print(f"待交付 {len(sources)} 条 → {dest_dir}\n")
    ok, bad = [], []
    for i, src in enumerate(sources, 1):
        name = deliver_name(src)
        print(f"[{i}/{len(sources)}] {src.name}")
        if not name:
            print("    文件名里没解析出日期，跳过")
            bad.append(src.name)
            continue

        try:
            spec = probe(src)
        except subprocess.CalledProcessError:
            print("    读取失败（可能仍在写入），跳过")
            bad.append(src.name)
            continue
        expect = (EXPECT[0], EXPECT[1], args.frames)
        if spec != expect:
            print(f"    规格不符 期望{expect} 实际{spec} → 不交付")
            bad.append(src.name)
            continue
        print(f"    规格 {spec[0]}x{spec[1]} / {spec[2]}帧 ✓")

        dst = dest_dir / name
        if dst.exists():
            print(f"    交付目录已存在同名文件，跳过：{name}")
            bad.append(src.name)
            continue

        if args.dry_run:
            print(f"    [dry-run] 将交付为 {name}  ({src.stat().st_size / 1024 / 1024:.1f} MB)")
            ok.append(name)
            continue

        src_md5 = md5(src)
        dst.parent.mkdir(parents=True, exist_ok=True)
        with open(src, "rb") as fin, open(dst, "wb") as fout:
            for chunk in iter(lambda: fin.read(1 << 20), b""):
                fout.write(chunk)
        dst_md5 = md5(dst)
        if src_md5 != dst_md5:
            print(f"    MD5 不一致！src={src_md5} dst={dst_md5}")
            bad.append(src.name)
            continue

        print(f"    → {name}  {dst.stat().st_size / 1024 / 1024:.1f} MB  MD5 一致 ({src_md5[:12]}…)")
        ok.append(name)

    print(f"\n交付成功 {len(ok)} 条，未交付 {len(bad)} 条")
    if bad:
        for n in bad:
            print("  ×", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    raise SystemExit(main())
