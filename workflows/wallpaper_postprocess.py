#!/usr/bin/env python
"""把 Agnes Video 生成的竖屏视频转成手机动态壁纸。

默认取 output/ 下最新的 agnes_video_*.mp4，缩放到 1080x1920（居中裁剪，不变形）、
去音轨、H.264 重编码并加 faststart，输出到 output/wallpaper/。

用法：
    python workflows/wallpaper_postprocess.py                 # 处理最新生成的视频
    python workflows/wallpaper_postprocess.py 某视频.mp4       # 指定文件
    python workflows/wallpaper_postprocess.py --list           # 列出可选视频
    python workflows/wallpaper_postprocess.py --loop-fade 0.8  # 首尾交叉淡化兜底循环
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

COMFY_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = COMFY_ROOT / "output"
WALLPAPER_DIR = OUTPUT_DIR / "wallpaper"
SOURCE_GLOB = "agnes_video_*.mp4"

FFMPEG_DIR = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin")


def resolve_tool(name, explicit):
    if explicit:
        return Path(explicit)
    found = shutil.which(name)
    if found:
        return Path(found)
    return FFMPEG_DIR / (name + ".exe")


def parse_rate(rate):
    """'30000/1001' -> 29.97；异常值返回 0.0。"""
    if not rate or "/" not in rate:
        return 0.0
    num, _, den = rate.partition("/")
    try:
        return float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe(path, ffprobe):
    cmd = [
        str(ffprobe), "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,duration",
        "-show_entries", "format=duration",
        "-of", "json", str(path),
    ]
    info = json.loads(subprocess.run(cmd, capture_output=True, text=True, check=True).stdout)
    stream = info["streams"][0]
    duration = float(info.get("format", {}).get("duration") or stream.get("duration") or 0.0)
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": parse_rate(stream.get("r_frame_rate")),
        "duration": duration,
    }


def build_filter(width, height, fps, duration, loop_fade):
    """拼视频滤镜链：可选首尾交叉淡化 + 缩放居中裁剪。"""
    tail = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1,fps={fps}[vout]"
    )
    if not loop_fade:
        return tail
    fade = min(loop_fade, duration / 3.0)
    head = str(round(duration - fade, 3))
    return (
        f"split=3[a][b][c];"
        f"[a]trim=0:{fade},setpts=PTS-STARTPTS[head];"
        f"[b]trim=0:{head},setpts=PTS-STARTPTS[mid];"
        f"[c]trim={head}:{duration},setpts=PTS-STARTPTS[tail];"
        f"[tail][head]xfade=transition=fade:duration={fade}:offset=0[xf];"
        f"[mid][xf]concat=n=2:v=1:a=0[vcat];"
        f"[vcat]{tail}"
    )


def list_videos():
    videos = sorted(OUTPUT_DIR.glob(SOURCE_GLOB), key=os.path.getmtime, reverse=True)
    if not videos:
        print(f"未在 {OUTPUT_DIR} 找到 {SOURCE_GLOB}")
        return []
    print(f"{OUTPUT_DIR} 下的 Agnes 视频（新→旧）：")
    for i, path in enumerate(videos, 1):
        stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        print(f"  {i}. {path.name}  ({stamp}, {path.stat().st_size / 1024 / 1024:.1f} MB)")
    return videos


def convert(src, dst, args, ffmpeg, ffprobe):
    """单文件转换：缩放居中裁剪 + 可选首尾淡化 + H.264 重编码。"""
    info = probe(src, ffprobe)
    fps = args.fps or info["fps"] or 30.0
    if not 1 <= fps <= 60:
        fps = 30.0

    loop_fade = args.loop_fade
    if loop_fade and (info["duration"] <= 0 or loop_fade * 2 >= info["duration"]):
        print(f"  时长 {info['duration']:.2f}s 太短，跳过首尾淡化")
        loop_fade = 0

    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(ffmpeg), "-y", "-i", str(src),
        "-filter_complex",
        build_filter(args.width, args.height, fps, info["duration"], loop_fade),
        "-map", "[vout]",
    ]
    if args.keep_audio:
        cmd += ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "128k", "-shortest"]
    else:
        cmd += ["-an"]
    cmd += [
        "-c:v", "libx264", "-preset", "medium", "-crf", str(args.crf),
        "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.1",
        "-movflags", "+faststart", str(dst),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return info


def main():
    parser = argparse.ArgumentParser(description="Agnes 视频 → 手机动态壁纸")
    parser.add_argument("input", nargs="?", help="输入 mp4，省略则取 output/ 下最新生成的")
    parser.add_argument("--list", action="store_true", help="列出 output/ 下可选视频")
    parser.add_argument("-w", "--width", type=int, default=1080, help="输出宽，默认 1080")
    parser.add_argument("-H", "--height", type=int, default=1920, help="输出高，默认 1920")
    parser.add_argument("--fps", type=float, default=0, help="输出帧率，默认跟随源文件")
    parser.add_argument("--crf", type=int, default=20, help="H.264 质量，越小越清晰，默认 20")
    parser.add_argument("--loop-fade", type=float, default=0,
                        help="首尾交叉淡化秒数（首尾帧不够一致时的兜底，默认 0 关闭）")
    parser.add_argument("--keep-audio", action="store_true", help="保留音轨（默认去掉）")
    parser.add_argument("--ffmpeg", help="ffmpeg 路径")
    parser.add_argument("--ffprobe", help="ffprobe 路径")
    parser.add_argument("-o", "--output", help="输出文件路径")
    parser.add_argument("--all", action="store_true",
                        help="批量处理 output/wallpaper/ 下所有成片")
    args = parser.parse_args()

    if args.list:
        list_videos()
        return 0

    ffmpeg = resolve_tool("ffmpeg", args.ffmpeg)
    ffprobe = resolve_tool("ffprobe", args.ffprobe)
    for tool in (ffmpeg, ffprobe):
        if not tool.exists():
            print(f"找不到 {tool.name}，请用 --ffmpeg / --ffprobe 指定路径")
            return 1

    if args.all:
        sources = sorted(p for p in WALLPAPER_DIR.glob("*.mp4") if p.is_file())
        if not sources:
            print(f"{WALLPAPER_DIR} 下没有成片")
            return 1
        final_dir = WALLPAPER_DIR / f"{args.width}x{args.height}"
        print(f"批量处理 {len(sources)} 个成片 → {final_dir}")
        failed = []
        for i, src in enumerate(sources, 1):
            dst = final_dir / src.name
            try:
                convert(src, dst, args, ffmpeg, ffprobe)
            except subprocess.CalledProcessError as exc:
                tail = (exc.stderr or b"").decode("utf-8", "ignore").strip().splitlines()
                print(f"  [{i}/{len(sources)}] {src.name}  失败：{tail[-1] if tail else exc}")
                failed.append(src.name)
                continue
            print(f"  [{i}/{len(sources)}] {src.name}  {dst.stat().st_size / 1024 / 1024:.1f} MB")
        print(f"完成 {len(sources) - len(failed)}/{len(sources)} → {final_dir}")
        return 1 if failed else 0

    src = Path(args.input) if args.input else None
    if src is None:
        videos = sorted(OUTPUT_DIR.glob(SOURCE_GLOB), key=os.path.getmtime, reverse=True)
        if not videos:
            print(f"未在 {OUTPUT_DIR} 找到 {SOURCE_GLOB}，请先跑一次 ComfyUI 工作流")
            return 1
        src = videos[0]
    if not src.is_absolute():
        src = OUTPUT_DIR / src
    if not src.exists():
        print(f"输入文件不存在：{src}")
        return 1

    if args.output:
        dst = Path(args.output)
    else:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = WALLPAPER_DIR / f"wallpaper_{stamp}.mp4"

    info = convert(src, dst, args, ffmpeg, ffprobe)
    print(f"源：{src.name}  {info['width']}x{info['height']}  {info['duration']:.2f}s")
    print(f"完成：{dst}  {dst.stat().st_size / 1024 / 1024:.1f} MB")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    sys.exit(main())
