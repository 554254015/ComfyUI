#!/usr/bin/env python
"""Agnes 视频队列满时的高频重试提交。

队列满时 API 立即返回 503 video_queue_full，不需要走 ComfyUI 队列等待。
这里直接打接口，每 3 秒重试一次，抢到队列空档就提交，然后轮询到出片。

用法：
    python workflows/quick_agnes_retry.py --image "雪中星愿：蓝发少女的冬日微笑_4K_upscaled.png"
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "custom_nodes" / "agnes_video"))
import nodes as A  # noqa: E402

WF_PATH = ROOT / "workflows" / "phone_live_wallpaper_agnes.json"
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
WALLPAPER_DIR = OUTPUT_DIR / "wallpaper"

WIDGET_KEYS = [
    "prompt", "mode", "seconds", "aspect_ratio", "api_key",
    "seed", "gitee_token", "gitee_owner", "gitee_repo",
]

FFPROBE = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffprobe.exe")
FPS = 24


def frame_count(path):
    out = subprocess.run(
        [str(FFPROBE), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=nb_frames", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return int(out.stdout.strip() or 0)


def load_config():
    wf = json.loads(WF_PATH.read_text(encoding="utf-8"))
    node = next(n for n in wf["nodes"] if n["type"] == "AgnesVideoFlash")
    cfg = dict(zip(WIDGET_KEYS, node["widgets_values"]))
    keys = json.loads((ROOT / "workflows" / ".local_keys.json").read_text(encoding="utf-8"))
    if keys.get("agnes_api_key"):
        cfg["api_key"] = keys["agnes_api_key"]
    if keys.get("gitee_token"):
        cfg["gitee_token"] = keys["gitee_token"]
    return cfg


def submit_until_queued(cfg, payload, interval):
    """队列满就重试，直到拿到 video_id。"""
    start = time.time()
    attempt = 0
    while True:
        attempt += 1
        try:
            resp = requests.post(
                f"{A.BASE_URL}/videos",
                headers={"Authorization": f"Bearer {cfg['api_key']}",
                         "Content-Type": "application/json"},
                json=payload, timeout=60,
            )
        except requests.RequestException as exc:
            print(f"  第 {attempt} 次 网络异常 {type(exc).__name__}，{interval}s 后重试", flush=True)
            time.sleep(interval)
            continue

        if resp.status_code == 200:
            body = resp.json()
            vid = body.get("video_id")
            if not vid:
                raise RuntimeError(f"200 但没有 video_id: {body}")
            print(f"  第 {attempt} 次 抢到队列，video_id={vid}  "
                  f"等待 {time.time() - start:.0f}s", flush=True)
            return vid

        code = ""
        try:
            code = resp.json().get("code", "")
        except Exception:
            pass
        print(f"  第 {attempt} 次 {resp.status_code} {code}，{interval}s 后重试", flush=True)
        time.sleep(interval)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True, help="input/ 下的图片文件名")
    ap.add_argument("--interval", type=float, default=3.0, help="队列满时的重试间隔（秒）")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--seconds", type=int, default=0,
                    help="覆盖工作流里的时长；workflows/ 那份配置写的是 4，要 8 秒必须显式传")
    ap.add_argument("--prompt-file", default="",
                    help="用文件内容覆盖工作流 prompt；空=用工作流配置")
    ap.add_argument("--last-image", default="",
                    help="末帧图（input/ 下的文件名）。keyframe 有首末两帧时模型被强制走完这段动作；"
                         "空=用首帧图，等于首末同帧")
    ap.add_argument("--no-last", action="store_true",
                    help="只传首帧，不给末帧约束，模型运动自由度更大（循环靠 loop_seam 收口）")
    ap.add_argument("--tries", type=int, default=4, help="时长不足 8 秒时最多重提交次数")
    args = ap.parse_args()

    cfg = load_config()
    if args.seconds:
        cfg["seconds"] = args.seconds
    if args.prompt_file:
        cfg["prompt"] = Path(args.prompt_file).read_text(encoding="utf-8").strip()
    src = INPUT_DIR / args.image
    if not src.exists():
        raise SystemExit(f"图片不存在：{src}")

    print(f"上传首帧到图床：{src.name}", flush=True)
    frame_url = A.upload_to_gitee(
        Image.open(src).convert("RGB"),
        cfg["gitee_token"], cfg["gitee_owner"], cfg["gitee_repo"],
    )
    print(f"  图床 URL 就绪", flush=True)

    last_url = frame_url
    if args.last_image:
        last_src = INPUT_DIR / args.last_image
        if not last_src.exists():
            raise SystemExit(f"末帧图不存在：{last_src}")
        last_url = A.upload_to_gitee(
            Image.open(last_src).convert("RGB"),
            cfg["gitee_token"], cfg["gitee_owner"], cfg["gitee_repo"],
        )
        print(f"  末帧图就绪：{last_src.name}", flush=True)

    payload = {
        "model": A.MODEL_ID,
        "prompt": cfg["prompt"],
        "mode": "keyframe",
        "seconds": str(cfg["seconds"]),
        "size": "720P",
        # keyframe 模式的输出比例跟随首帧图，带上 aspect_ratio 会被 400 拒
        "first_frame": frame_url,
        "seed": args.seed,
    }
    if not args.no_last:
        payload["last_frame"] = last_url

    stem = src.stem
    if stem.endswith("_4K_upscaled"):
        stem = stem[: -len("_4K_upscaled")]
    dst = WALLPAPER_DIR / f"{stem}_4K_upscaled_wallpaper.mp4"
    WALLPAPER_DIR.mkdir(parents=True, exist_ok=True)
    min_frames = int(cfg["seconds"] * FPS * 0.95)

    for attempt in range(1, args.tries + 1):
        print(f"第 {attempt}/{args.tries} 次生成（{cfg['seconds']} 秒）", flush=True)
        vid = submit_until_queued(cfg, payload, args.interval)

        print("  轮询生成进度", flush=True)
        video_url = A.poll_video_task(cfg["api_key"], vid, timeout=1800, interval=3)

        tmp = WALLPAPER_DIR / f"_tmp_{stem}.mp4"
        A.download_video(video_url, tmp)
        frames = frame_count(tmp)
        print(f"  拿到 {frames} 帧", flush=True)
        if frames >= min_frames:
            tmp.replace(dst)
            print(f"完成 → {dst}  ({dst.stat().st_size / 1024 / 1024:.1f} MB)", flush=True)
            return
        print(f"  不足 {min_frames} 帧（云端降级成短时长），丢弃重提交", flush=True)
        tmp.unlink()

    raise SystemExit(f"连续 {args.tries} 次都没拿到 {cfg['seconds']} 秒成片")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    main()
