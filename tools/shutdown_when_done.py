"""壁纸管线跑完后自动关机。

三个条件同时静止满 --idle 分钟才触发：ComfyUI 队列空、没有管线进程、监控目录没有新文件。
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

import psutil

COMFY = "http://127.0.0.1:8188"

PIPELINE_MARKERS = (
    "upscale_wallpapers.py",
    "upscale_video.py",
    "run_wallpaper_batch.py",
    "quick_agnes_retry.py",
    "gen_wallpaper_motion.py",
    "loop_seam.py",
    "deliver_wallpaper.py",
    "batch_live_wallpaper.py",
    "wallpaper_upscale.py",
    "image_upscale.py",
    "regen_candidates.py",
    "landscape_prep.py",
    "run_v3_all.sh",
    "ffmpeg",
)

WATCH_DIRS = (
    r"E:\doc\Picture\壁纸\GPTImage2\待超分壁纸",
    r"E:\doc\Picture\壁纸\GPTImage2\重绘超分后的图片",
    r"E:\doc\Picture\壁纸\GPTImage2\动态壁纸",
    r"E:\doc\Picture\壁纸\GPTImage2\comfyUI生成的动态壁纸",
    r"E:\doc\Picture\壁纸\GPTImage2\动态壁纸_横版",
    r"E:\doc\Picture\壁纸\GPTImage2\comfyUI生成的动态壁纸_横版",
    r"D:\space\ComfyUI\output\wallpaper",
    r"D:\space\ComfyUI\output\upscaled",
)

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shutdown_watchdog.log")


def log(msg, echo=True):
    line = f"[{time.strftime('%m-%d %H:%M:%S')}] {msg}"
    if echo:
        print(line, flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def queue_state():
    """返回 (running, pending)；ComfyUI 连不上返回 None。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(COMFY + "/queue", timeout=5) as r:
            data = json.load(r)
    except Exception:
        return None
    return len(data.get("queue_running") or []), len(data.get("queue_pending") or [])


def pipeline_procs():
    """返回正在跑的管线进程 [(pid, 匹配关键字)]，跳过自己和父进程。"""
    skip = {os.getpid(), os.getppid()}
    hits = []
    for proc in psutil.process_iter(["pid", "cmdline"]):
        if proc.info["pid"] in skip:
            continue
        cmd = " ".join(proc.info["cmdline"] or []).lower()
        if not cmd:
            continue
        for marker in PIPELINE_MARKERS:
            if marker in cmd:
                hits.append((proc.info["pid"], marker))
                break
    return hits


def newest_file_mtime():
    """监控目录里最新的文件修改时间，没文件返回 0。"""
    newest = 0.0
    for root in WATCH_DIRS:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            if dirpath[len(root):].count(os.sep) >= 2:
                dirnames[:] = []
            for name in filenames:
                try:
                    mtime = os.stat(os.path.join(dirpath, name)).st_mtime
                except OSError:
                    continue
                if mtime > newest:
                    newest = mtime
    return newest


def countdown(seconds):
    """倒计时关机，Ctrl+C 中止。"""
    log(f"条件满足，{seconds} 秒后关机。按 Ctrl+C 取消。")
    try:
        for left in range(seconds, 0, -1):
            print(f"\r  关机倒计时 {left:>3}s  （Ctrl+C 取消）", end="", flush=True)
            time.sleep(1)
        print()
    except KeyboardInterrupt:
        print()
        log("已取消关机，看门狗退出。")
        return False
    subprocess.run(["shutdown", "/s", "/t", "5"], check=False)
    log("已下发关机命令（5 秒后执行，可 shutdown /a 取消）。")
    return True


def main():
    ap = argparse.ArgumentParser(description="壁纸管线跑完自动关机")
    ap.add_argument("--idle", type=float, default=10, help="静止多少分钟算跑完，默认 10")
    ap.add_argument("--interval", type=float, default=60, help="轮询间隔秒数，默认 60")
    ap.add_argument("--countdown", type=int, default=60, help="关机倒计时秒数，默认 60")
    ap.add_argument("--dry-run", action="store_true", help="只判定不关机")
    ap.add_argument("--once", action="store_true", help="判定一次就退出，调试用")
    args = ap.parse_args()

    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass

    log(
        f"看门狗启动 pid={os.getpid()} 静默阈值={args.idle:g}分钟 "
        f"轮询={args.interval:g}s" + ("  [dry-run]" if args.dry_run else "")
    )

    idle_seconds = args.idle * 60
    last_active = time.time()

    while True:
        state = queue_state()
        if state is None:
            running, pending, queue_txt = 0, 0, "ComfyUI 未响应"
        else:
            running, pending = state
            queue_txt = f"队列 {running}跑/{pending}排"

        procs = pipeline_procs()
        proc_txt = "无" if not procs else " ".join(f"{m}({pid})" for pid, m in procs)

        now = time.time()
        newest = newest_file_mtime()
        age = (now - newest) / 60 if newest else None
        file_txt = "无文件" if age is None else f"最新 {age:.0f} 分钟前"

        busy = running > 0 or pending > 0 or bool(procs) or (newest and now - newest < idle_seconds)
        if busy:
            last_active = now
        quiet = (now - last_active) / 60

        log(f"{queue_txt} | 进程 {proc_txt} | {file_txt} | 静止 {quiet:.1f}/{args.idle:g} 分钟")

        if not busy and quiet >= args.idle:
            if args.dry_run:
                log("已达关机条件，dry-run 不执行。")
                return 0
            countdown(args.countdown)
            return 0

        if args.once:
            return 0

        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
