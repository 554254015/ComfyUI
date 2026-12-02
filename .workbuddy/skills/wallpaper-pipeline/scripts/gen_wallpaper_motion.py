"""Agnes 动态壁纸生成（可指定 prompt / 可选不传末帧）。

与原 worklow phone_live_wallpaper_agnes.json 的区别:
- --prompt-file 覆盖 prompt，不动工作流 json
- --no-last 只传首帧，让模型有更大运动自由度（循环靠后期 crossfade 缝合）
- 凭据仍从工作流 json 读取，不硬编码

用法:
    python gen_wallpaper_motion.py <input_img> --prompt-file=p.txt [--no-last] [--seconds=8] [--seed=N] [--out=DIR] [--aspect=4:3]
"""
import json, os, sys, time, uuid, shutil

# 本机 HTTP_PROXY 无 NO_PROXY 白名单，会拦掉发往 127.0.0.1:8188 的请求
os.environ["NO_PROXY"] = os.environ.get("NO_PROXY", "") + ",127.0.0.1,localhost"

import requests

SERVER = "http://127.0.0.1:8188"
WF = r"D:\space\ComfyUI\user\default\workflows\phone_live_wallpaper_agnes.json"
VIDEO_OUT = r"E:\doc\Picture\壁纸\GPTImage2\comfyUI生成的动态壁纸"
# Agnes 原片(704x1280)先落草稿区，超分+缝合后的成品才进 VIDEO_OUT
# 动态壁纸\ 是用户人工检查后的自留区，管线不写
MID_OUT = r"D:\space\ComfyUI\output\wallpaper"
KEYS = ["prompt", "mode", "seconds", "aspect_ratio", "api_key",
        "seed", "gitee_token", "gitee_owner", "gitee_repo"]


def load_cfg():
    for n in json.load(open(WF, encoding="utf-8"))["nodes"]:
        if n.get("type") == "AgnesVideoFlash":
            return dict(zip(KEYS, n["widgets_values"]))
    raise RuntimeError("AgnesVideoFlash node not found")


def build(img, cfg, prompt, use_last, seconds, seed):
    node = {
        "prompt": prompt,
        "mode": cfg["mode"],
        "seconds": seconds,
        "aspect_ratio": cfg["aspect_ratio"],
        "api_key": cfg["api_key"],
        "first_frame": ["1", 0],
        "seed": seed,
        "gitee_token": cfg["gitee_token"],
        "gitee_owner": cfg["gitee_owner"],
        "gitee_repo": cfg["gitee_repo"],
    }
    if use_last:
        node["last_frame"] = ["1", 0]
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": img}},
        "2": {"class_type": "AgnesVideoFlash", "inputs": node},
        "3": {"class_type": "PreviewAny", "inputs": {"source": ["2", 0]}},
    }


def wait_server(timeout=900):
    """ComfyUI 冷启动要 4-5 分钟（comfy_kitchen 首次编译），先等它监听。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if requests.get(f"{SERVER}/system_stats", timeout=3).status_code == 200:
                print(f"server ready after {time.time()-t0:.0f}s", flush=True)
                return
        except Exception:
            pass
        time.sleep(5)
    raise TimeoutError(f"ComfyUI not ready within {timeout}s")


def run(img, prompt, use_last, seconds, seed, out_dir, tag, aspect=None):
    cfg = load_cfg()
    if aspect:
        cfg["aspect_ratio"] = aspect
    pid = requests.post(f"{SERVER}/prompt", json={
        "prompt": build(img, cfg, prompt, use_last, seconds, seed),
        "client_id": str(uuid.uuid4())}).json()["prompt_id"]
    print(f"queued {pid}  img={img} seconds={seconds} last_frame={use_last}", flush=True)

    t0, last = time.time(), 0
    while time.time() - t0 < 1800:
        h = requests.get(f"{SERVER}/history/{pid}").json()
        if pid in h:
            hist = h[pid]
            break
        if int(time.time() - t0) - last >= 30:
            last = int(time.time() - t0)
            print(f"    ...{last}s", flush=True)
        time.sleep(5)
    else:
        raise TimeoutError(pid)

    st = hist.get("status", {})
    if st.get("status_str") == "error":
        raise RuntimeError("COMFY ERROR: " + json.dumps(st.get("messages", []), ensure_ascii=False)[:800])

    vpath = None
    for outs in hist.get("outputs", {}).values():
        for v in outs.values():
            cand = v[0] if isinstance(v, list) and v else v
            if isinstance(cand, str) and cand.endswith(".mp4"):
                vpath = cand
    if not vpath:
        raise RuntimeError("no mp4 in outputs: " + json.dumps(hist, ensure_ascii=False)[:400])

    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, tag + ".mp4")
    shutil.copyfile(vpath, dst)
    print(f"-> {dst} ({os.path.getsize(dst)/1024/1024:.1f}MB) {time.time()-t0:.0f}s", flush=True)
    return dst


if __name__ == "__main__":
    src, prompt_file, out_dir, tag = None, None, VIDEO_OUT, None
    seconds, seed, use_last = 8, 0, True
    aspect = None
    retry_max, retry_gap = 6, 60
    for a in sys.argv[1:]:
        if a.startswith("--retry-max="):
            retry_max = int(a.split("=", 1)[1])
        elif a.startswith("--retry-gap="):
            retry_gap = int(a.split("=", 1)[1])
        elif a.startswith("--prompt-file="):
            prompt_file = a.split("=", 1)[1]
        elif a.startswith("--out="):
            out_dir = a.split("=", 1)[1]
        elif a.startswith("--tag="):
            tag = a.split("=", 1)[1]
        elif a.startswith("--seconds="):
            seconds = int(a.split("=", 1)[1])
        elif a.startswith("--seed="):
            seed = int(a.split("=", 1)[1])
        elif a == "--no-last":
            use_last = False
        elif a.startswith("--aspect="):
            aspect = a.split("=", 1)[1]
        else:
            src = a
    if not src or not prompt_file:
        print(__doc__); sys.exit(1)
    prompt = open(prompt_file, encoding="utf-8").read().strip()
    print(f"prompt {len(prompt)} chars\n", flush=True)
    wait_server()

    # Agnes 偶发 503(队列满) / 429(限流)，按 retry_gap 递增退避重试
    for attempt in range(1, retry_max + 1):
        try:
            run(src, prompt, use_last, seconds, seed, out_dir,
                tag or os.path.splitext(src)[0], aspect)
            break
        except RuntimeError as e:
            msg = str(e)
            if ("503" not in msg and "429" not in msg) or attempt == retry_max:
                raise
            wait = retry_gap
            print(f"  [queue busy] retry {attempt}/{retry_max - 1} in {wait}s", flush=True)
            time.sleep(wait)
