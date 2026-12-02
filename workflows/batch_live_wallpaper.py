#!/usr/bin/env python
"""批量把 ComfyUI input/ 下的 9:16 竖图做成 Agnes 动态壁纸。

走 ComfyUI 的 /prompt 接口逐个提交工作流，等价于在界面上点 Run，
所以界面里能看到队列和进度。串行执行：等一张出完再提交下一张，避免 Agnes 侧限流。
成片按原图名重命名到 output/wallpaper/，方便对号入座。

运行参数读 workflows/phone_live_wallpaper_agnes.json，凭据从 workflows/.local_keys.json 覆盖。

用法：
    python workflows/batch_live_wallpaper.py --dry-run        # 只看会跑哪些图
    python workflows/batch_live_wallpaper.py --limit 1        # 先跑一张验证
    python workflows/batch_live_wallpaper.py                  # 跑全部
    python workflows/batch_live_wallpaper.py --images a.png b.png
"""

import argparse
import json
import os
import traceback
import subprocess
import time
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

COMFY = "http://127.0.0.1:8188"
ROOT = Path(__file__).resolve().parent.parent
WF_PATH = ROOT / "workflows/phone_live_wallpaper_agnes.json"
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
WALLPAPER_DIR = OUTPUT_DIR / "wallpaper"
LOG_PATH = WALLPAPER_DIR / "batch_log.json"
FFMPEG = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe")
FFPROBE = Path(r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffprobe.exe")
THUMB = (360, 640)
REGIONS = {"bg_top": (0.00, 0.25), "subject": (0.25, 0.75), "bg_bottom": (0.75, 1.00)}

WIDGET_KEYS = [
    "prompt", "mode", "seconds", "aspect_ratio", "api_key",
    "seed", "gitee_token", "gitee_owner", "gitee_repo",
]


def request(url, payload=None, timeout=60):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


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


def video_duration(video_path):
    out = subprocess.run(
        [str(FFPROBE), "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def extract_frame(video_path, seconds):
    tmp = OUTPUT_DIR / f"_batchv_{Path(video_path).stem}_{seconds:.2f}.png"
    subprocess.run([
        str(FFMPEG), "-y", "-ss", str(seconds), "-i", str(video_path),
        "-vframes", "1", str(tmp),
    ], check=True, capture_output=True)
    return tmp


def dhash(img, size=9):
    gray = img.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    arr = np.array(gray)
    bits = (arr[:, 1:] > arr[:, :-1]).flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return val


def hamming(a, b):
    x = a ^ b
    dist = 0
    while x:
        dist += 1
        x &= x - 1
    return dist


def hue_hist(img, bins=16):
    h = np.array(img.convert("HSV"))[:, :, 0].flatten()
    hist = np.histogram(h, bins=bins, range=(0, 256))[0].astype(float)
    return hist / (hist.sum() or 1.0)


def brightness(img):
    return float(np.array(img.convert("L")).mean())


def crop_region(img, top, bottom):
    w, h = img.size
    return img.crop((0, int(h * top), w, int(h * bottom)))


def region_metrics(src, frame):
    out = {}
    for name, (top, bottom) in REGIONS.items():
        a, b = crop_region(src, top, bottom), crop_region(frame, top, bottom)
        ha, hb = hue_hist(a), hue_hist(b)
        corr = float(np.corrcoef(ha, hb)[0, 1])
        la, lb = brightness(a), brightness(b)
        out[name] = {
            "corr": corr,
            "dhash": hamming(dhash(a), dhash(b)),
            "brightness": (lb / la) if la > 1 else 1.0,
        }
    return out


def worst_case(per_frame):
    worst = {}
    for name in REGIONS:
        entries = [f[name] for f in per_frame]
        worst[name] = {
            "corr": min(e["corr"] for e in entries),
            "dhash": max(e["dhash"] for e in entries),
            "brightness": min(e["brightness"] for e in entries),
        }
    return worst


SEVERITY_RANK = {"none": 0, "minor": 1, "severe": 2}
SEVERITY_RANK["unverified"] = 0

# 轻微 / 严重的分界：亮度、色调相关、结构差异
MINOR = {"brightness": 0.85, "corr": 0.80, "dhash": 18}
SEVERE = {"brightness": 0.65, "corr": 0.50, "dhash": 32}

# 日夜摆幅：视频自身最亮帧 / 最暗帧。跟原图比只能看出整体偏亮偏暗，
# 抓不住「白天→变夜→回白天」这种中途凹陷，所以要跟视频自己的第 0 帧比。
SWING_MINOR = 1.15
SWING_SEVERE = 1.35


def timeline_swing(video_path):
    """返回视频自身的最大亮度摆幅（跨三个分区）。"""
    dur = video_duration(video_path)
    lums = []
    # 只采到 90% 处：末帧与首帧相同（keyframe 模式钉死），采到文件尾反而会抽空帧
    for pos in (0.0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9):
        frame = Image.open(extract_frame(video_path, dur * pos)).convert("RGB")
        frame.thumbnail(THUMB, Image.Resampling.LANCZOS)
        arr = np.asarray(frame).astype(np.float32)
        h = arr.shape[0]
        top, bot = int(h * 0.25), int(h * 0.75)
        lums.append((arr[:top].mean(), arr[top:bot].mean(), arr[bot:].mean()))
    lums = np.array(lums)
    return float((lums.max(axis=0) / np.maximum(lums.min(axis=0), 1e-6)).max())

# Agnes 对高频请求会返回 429，每次成功生成后主动冷却
COOLDOWN = 15


def diagnose(worst):
    """返回 (问题列表, 严重度)。严重度分 none / minor / severe 三档。"""
    problems = []
    severity = "none"

    def bump(sev):
        nonlocal severity
        if SEVERITY_RANK[sev] > SEVERITY_RANK[severity]:
            severity = sev

    def check(name, m, check_color=True):
        if m["brightness"] < SEVERE["brightness"]:
            problems.append(f"{name}严重变暗({m['brightness']:.2f})")
            bump("severe")
        elif m["brightness"] < MINOR["brightness"]:
            problems.append(f"{name}轻微变暗({m['brightness']:.2f})")
            bump("minor")
        if m["dhash"] > SEVERE["dhash"]:
            problems.append(f"{name}严重变化(dHash={m['dhash']})")
            bump("severe")
        elif m["dhash"] > MINOR["dhash"]:
            problems.append(f"{name}轻微变化(dHash={m['dhash']})")
            bump("minor")
        if check_color:
            if m["corr"] < SEVERE["corr"]:
                problems.append(f"{name}严重变色({m['corr']:.2f})")
                bump("severe")
            elif m["corr"] < MINOR["corr"]:
                problems.append(f"{name}轻微变色({m['corr']:.2f})")
                bump("minor")

    check("bg_top", worst["bg_top"])
    check("bg_bottom", worst["bg_bottom"])
    check("subject", worst["subject"])
    return problems, severity


def score_worst(worst):
    s = 0.0
    for name in REGIONS:
        m = worst[name]
        s += (1 - m["brightness"]) * 100
        s += (1 - m["corr"]) * 50
        s += m["dhash"]
    return s


def verify_video(video_path, source_path):
    dur = video_duration(video_path)
    src = Image.open(source_path).convert("RGB")
    src.thumbnail(THUMB, Image.Resampling.LANCZOS)
    per_frame = []
    for pos in (0.25, 0.5, 0.75):
        frame = Image.open(extract_frame(video_path, dur * pos)).convert("RGB")
        frame.thumbnail(THUMB, Image.Resampling.LANCZOS)
        per_frame.append(region_metrics(src, frame))
    worst = worst_case(per_frame)
    problems, severity = diagnose(worst)

    # 日夜漂移是这套壁纸最容易翻车的地方，单独判一档
    swing = timeline_swing(video_path)
    if swing >= SWING_SEVERE:
        problems.append(f"日夜/明暗漂移({swing:.2f}x)")
        severity = "severe"
    elif swing >= SWING_MINOR and SEVERITY_RANK[severity] < SEVERITY_RANK["minor"]:
        problems.append(f"轻微明暗漂移({swing:.2f}x)")
        severity = "minor"
    return worst, problems, severity, swing


def build_graph(cfg, image_name):
    """与界面工作流等价的 API 图：LoadImage → Agnes → PreviewAny。"""
    inputs = {
        "prompt": cfg["prompt"],
        "mode": cfg["mode"],
        "seconds": cfg["seconds"],
        "aspect_ratio": cfg["aspect_ratio"],
        "api_key": cfg["api_key"],
        "seed": cfg["seed"],
        "gitee_token": cfg["gitee_token"],
        "gitee_owner": cfg["gitee_owner"],
        "gitee_repo": cfg["gitee_repo"],
    }
    if cfg["mode"] == "keyframe":
        inputs["first_frame"] = ["2", 0]
        inputs["last_frame"] = ["2", 0]
    elif cfg["mode"] == "reference":
        inputs["reference_images"] = ["2", 0]
    return {
        "2": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "3": {"class_type": "AgnesVideoFlash", "inputs": inputs},
        "5": {"class_type": "PreviewAny", "inputs": {"source": ["3", 0]}},
    }


def pick_images(min_long_edge):
    """input/ 下比例接近 9:16 且长边够大的图（即超分后的壁纸原图）。"""
    picked = []
    for path in sorted(INPUT_DIR.iterdir()):
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            continue
        try:
            with Image.open(path) as img:
                w, h = img.size
        except Exception:
            continue
        if abs(w / h - 9 / 16) > 0.06:
            continue
        if max(w, h) < min_long_edge:
            continue
        picked.append(path.name)
    return picked


def wait_done(prompt_id, timeout=1200, interval=3):
    start = time.time()
    grace = 45  # 提交后先给一段时间让它真正进入队列
    while time.time() - start < timeout:
        history = request(f"{COMFY}/history/{prompt_id}", timeout=30)
        item = history.get(prompt_id)
        if item and item.get("status", {}).get("completed"):
            return item["status"], item

        elapsed = time.time() - start
        if elapsed > grace:
            # 队列里没有、历史里也没有 → 任务已经丢失，别再空等
            queue = request(f"{COMFY}/queue", timeout=15)
            running = {str(x[1]) for x in queue.get("queue_running", [])}
            pending = {str(x[1]) for x in queue.get("queue_pending", [])}
            if prompt_id not in running and prompt_id not in pending:
                raise RuntimeError(f"任务 {prompt_id} 既不在队列也不在历史，判定失败")

        print(f"    等待中 {int(elapsed)}s", end="\r", flush=True)
        time.sleep(interval)
    raise TimeoutError(f"任务 {prompt_id} 超过 {timeout}s 未完成")


def error_text(status):
    for _, msg in status.get("messages", []):
        if isinstance(msg, dict):
            detail = msg.get("exception_message")
            if detail:
                return f"{msg.get('exception_type', 'Error')}: {detail}"
    return json.dumps(status, ensure_ascii=False)[:400]


def run_one(cfg, image_name, exclude=None):
    """生成一次，返回 output/ 下的临时 mp4 路径。"""
    before = {p.name for p in OUTPUT_DIR.glob("*.mp4")}
    if exclude:
        before.update(exclude)
    res = request(f"{COMFY}/prompt", {"prompt": build_graph(cfg, image_name),
                                      "client_id": "batch-live-wallpaper"}, timeout=60)
    prompt_id = res.get("prompt_id")
    if not prompt_id:
        raise RuntimeError(f"提交失败：{res}")

    status, _ = wait_done(prompt_id)
    if status.get("status_str") != "success":
        raise RuntimeError(error_text(status))

    new = sorted({p.name for p in OUTPUT_DIR.glob("*.mp4")} - before)
    if not new:
        raise RuntimeError("任务显示成功，但 output/ 下没有新 mp4")
    return OUTPUT_DIR / new[0]


def process_image(args, cfg, name, index, total):
    """处理单张图，返回 (record, kind)，kind 为 done / failed / skipped。"""
    dst = WALLPAPER_DIR / f"{Path(name).stem}_wallpaper.mp4"
    if not args.no_rename and not args.force and dst.exists():
        print(f"[{index}/{total}] {name}  已有成片，跳过")
        return {"image": name}, "skipped"

    if args.force and dst.exists():
        discarded = OUTPUT_DIR / "_discarded" / f"{dst.stem}_old.mp4"
        discarded.parent.mkdir(parents=True, exist_ok=True)
        os.replace(str(dst), str(discarded))
        print(f"    强制重跑，旧成片移到 {discarded.name}")

    src_path = INPUT_DIR / name
    do_verify = args.retries > 0 and src_path.exists()

    seen = set()
    best = None  # (tmp, rank, score, problems, severity)

    def discard(tmp, suffix):
        target = OUTPUT_DIR / "_discarded" / f"{tmp.stem}_{suffix}.mp4"
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(str(tmp), str(target))

    for attempt in range(args.retries + 1):
        attempt_label = f" 尝试 {attempt + 1}/{args.retries + 1}" if args.retries > 0 else ""
        print(f"\n[{index}/{total}] {name}{attempt_label}")
        run_cfg = dict(cfg)
        # seed=0 时 Agnes 内部命名只依赖时间戳，同一秒内会互相覆盖，
        # 所以用 attempt+1 作固定 seed：既避免文件名冲突，结果也可复现。
        run_cfg["seed"] = cfg["seed"] or (attempt + 1)
        t0 = time.time()
        try:
            tmp = run_one(run_cfg, name, exclude=seen)
            seen.add(tmp.name)
        except Exception as exc:
            msg = str(exc)
            print(f"    生成失败：{msg[:120]}")
            if "429" in msg:
                print("    Agnes 限流，冷却 90s")
                time.sleep(90)
            elif "既不在队列" in msg:
                print("    任务异常，冷却 20s")
                time.sleep(20)
            continue

        cost = int(time.time() - t0)
        size = tmp.stat().st_size / 1024 / 1024
        print(f"    完成 {cost}s  {size:.1f} MB")
        time.sleep(COOLDOWN)

        if not do_verify:
            best = (tmp, 0, 0.0, [], "unverified")
            break

        worst, problems, severity, swing = verify_video(tmp, src_path)
        sc = score_worst(worst) + max(0.0, swing - 1.0) * 100
        rank = SEVERITY_RANK[severity]
        print(f"    验证 [{severity}] score={sc:.1f} 摆幅={swing:.2f}x "
              f"问题={', '.join(problems) if problems else '无'}")

        if severity == "none":
            if best and best[0] != tmp:
                discard(best[0], "replaced")
            best = (tmp, rank, sc, problems, severity)
            break
        if best is None or rank < best[1] or (rank == best[1] and sc < best[2]):
            if best and best[0] != tmp:
                discard(best[0], "replaced")
            best = (tmp, rank, sc, problems, severity)
        else:
            discard(tmp, "discarded")

    if best is None:
        return {"image": name, "error": "所有尝试都未产出成片"}, "failed"

    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(str(best[0]), str(dst))
    severity = best[4]
    if severity == "unverified":
        print(f"    未验证（--retries 0 时不校验）→ {dst.name}")
        return {"image": name, "output": str(dst), "severity": "unverified"}, "done"
    if severity == "none":
        print(f"    无问题 → {dst.name}")
        return {"image": name, "output": str(dst), "severity": "none"}, "done"
    note = "轻微变化（可接受）" if severity == "minor" else "严重变化（建议重做）"
    print(f"    {note} → {dst.name} 问题={', '.join(best[3])}")
    return {"image": name, "output": str(dst), "severity": severity,
            "problems": best[3]}, "done"


def main():
    parser = argparse.ArgumentParser(description="批量生成 Agnes 动态壁纸")
    parser.add_argument("--images", nargs="*", help="显式指定 input/ 下的图片文件名")
    parser.add_argument("--min-edge", type=int, default=1800,
                        help="自动筛选的最小长边，默认 1800（筛掉 720p 小图）")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 张")
    parser.add_argument("--seconds", type=int, default=0, help="覆盖工作流里的时长")
    parser.add_argument("--seed", type=int, default=None, help="覆盖工作流里的 seed")
    parser.add_argument("--prompt", default="", help="覆盖工作流里的提示词")
    parser.add_argument("--mode", default="", help="覆盖工作流里的 mode(text/keyframe/reference)")
    parser.add_argument("--no-rename", action="store_true", help="保留 agnes_video_*.mp4 原名")
    parser.add_argument("--force", action="store_true", help="已有成片也重跑")
    parser.add_argument("--retries", type=int, default=0,
                        help="验证不通过时最多重试 N 次，默认 0（即不验证）")
    parser.add_argument("--dry-run", action="store_true", help="只列出待跑图片，不提交")
    args = parser.parse_args()

    cfg = load_config()
    if args.seconds:
        cfg["seconds"] = args.seconds
    if args.seed is not None:
        cfg["seed"] = args.seed
    if args.prompt:
        cfg["prompt"] = args.prompt
    if args.mode:
        cfg["mode"] = args.mode

    images = args.images or pick_images(args.min_edge)
    if args.limit:
        images = images[:args.limit]
    if not images:
        print(f"没有匹配的图片（检查 {INPUT_DIR}）")
        return 1

    print(f"待处理 {len(images)} 张，串行提交，每张约 1~3 分钟")
    for i, name in enumerate(images, 1):
        print(f"  {i}. {name}")
    if args.dry_run:
        return 0

    def already_done(name):
        return (WALLPAPER_DIR / f"{Path(name).stem}_wallpaper.mp4").exists()

    done, failed, skipped = [], [], []
    for i, name in enumerate(images, 1):
        try:
            record, kind = process_image(args, cfg, name, i, len(images))
        except Exception as exc:
            traceback.print_exc()
            record, kind = {"image": name, "error": str(exc)}, "failed"
        {"done": done, "failed": failed, "skipped": skipped}[kind].append(record)

    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text(json.dumps({"done": done, "failed": failed},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
    clean = sum(1 for d in done if d.get("severity") == "none")
    minor = sum(1 for d in done if d.get("severity") == "minor")
    severe = sum(1 for d in done if d.get("severity") == "severe")
    unverified = sum(1 for d in done if d.get("severity") == "unverified")
    print(f"\n完成 {len(done)} 张：无问题 {clean} / 轻微 {minor} / 严重 {severe} / "
          f"未验证 {unverified}，跳过 {len(skipped)} 张，失败 {len(failed)} 张")
    print(f"成片目录：{WALLPAPER_DIR}")
    print(f"日志：{LOG_PATH}")
    return 1 if failed or severe else 0


if __name__ == "__main__":
    try:
        __import__("sys").stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    raise SystemExit(main())
