"""批量超分壁纸：ComfyUI API + RealESRGAN_x4plus_anime_6B

每张源图跑一次 4x，然后 LANCZOS 降到两档:
  1080x1920 -> ComfyUI input/wall1080_XX.png（喂 Agnes 当首帧，比直接插值锐）
  2160x3840 -> 重绘超分后的图片/{原名}_4K_upscaled.png（静态 4K 成品）

中间 4x 原图用完即删，避免 D 盘被 4320x7680 的 png 占满。

**会写 manifest.json 到输出目录**，记录 idx / 源图名 / wall1080 文件名。
下游 run_wallpaper_batch.py 靠它把 prompt 和图片按**文件名**对上，
不再依赖「sorted 顺序恰好等于 prompts.json 的 idx」这种隐式约定。

用法: python upscale_wallpapers.py [源目录] [--out=DIR] [--force]
"""
import os, sys, time, uuid, json

os.environ["NO_PROXY"] = os.environ.get("NO_PROXY", "") + ",127.0.0.1,localhost"

import requests
from PIL import Image

SERVER = "http://127.0.0.1:8188"
INPUT = r"D:\space\ComfyUI\input"
OUTPUT = r"D:\space\ComfyUI\output"
SRC = r"E:\doc\Picture\壁纸\GPTImage2\待超分壁纸"
SR_OUT = r"E:\doc\Picture\壁纸\GPTImage2\重绘超分后的图片"
MODEL = "RealESRGAN_x4plus_anime_6B.pth"
TARGETS = [(1080, 1920), (2160, 3840)]


def build(img_name, prefix):
    return {
        "1": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": MODEL}},
        "2": {"class_type": "LoadImage", "inputs": {"image": img_name}},
        "3": {"class_type": "ImageUpscaleWithModel",
              "inputs": {"upscale_model": ["1", 0], "image": ["2", 0]}},
        "4": {"class_type": "SaveImage",
              "inputs": {"images": ["3", 0], "filename_prefix": prefix}},
    }


def wait_ready(timeout=600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if requests.get(f"{SERVER}/system_stats", timeout=3).status_code == 200:
                print(f"server ready ({time.time()-t0:.0f}s)", flush=True)
                return
        except Exception:
            pass
        time.sleep(3)
    raise TimeoutError("ComfyUI not ready —— 先手动启动 main.py，或跑 doctor.py 确认")


def run_one(ascii_name):
    """返回 4x png 的绝对路径"""
    prefix = "wp_sr_" + ascii_name
    pid = requests.post(f"{SERVER}/prompt", json={
        "prompt": build(ascii_name, prefix),
        "client_id": str(uuid.uuid4())}).json()["prompt_id"]

    t0, dots = time.time(), 0
    while time.time() - t0 < 900:
        h = requests.get(f"{SERVER}/history/{pid}").json()
        if pid in h:
            break
        if int(time.time() - t0) // 60 > dots:
            dots = int(time.time() - t0) // 60
            print(f"    ...{dots}min", flush=True)
        time.sleep(3)
    else:
        raise TimeoutError(pid)

    hist = h[pid]
    if hist.get("status", {}).get("status_str") == "error":
        raise RuntimeError(json.dumps(hist["status"].get("messages", []),
                                      ensure_ascii=False)[:600])

    for outs in hist.get("outputs", {}).values():
        for imgs in outs.get("images", []):
            p = os.path.join(OUTPUT, imgs.get("subfolder", ""), imgs["filename"])
            if os.path.exists(p):
                print(f"    4x done in {time.time()-t0:.0f}s", flush=True)
                return p
    raise RuntimeError("no png in outputs")


if __name__ == "__main__":
    force = "--force" in sys.argv
    for a in sys.argv[1:]:
        if a.startswith("--out="):
            SR_OUT = a.split("=", 1)[1]
        elif not a.startswith("--"):
            SRC = a

    os.makedirs(SR_OUT, exist_ok=True)
    os.makedirs(INPUT, exist_ok=True)
    files = sorted(f for f in os.listdir(SRC) if f.lower().endswith((".png", ".jpg")))
    print(f"{len(files)} source images -> {SR_OUT}\n", flush=True)

    manifest, todo = [], []
    for idx, fn in enumerate(files, 1):
        base = os.path.splitext(fn)[0]
        entry = {
            "idx": idx,
            "source": fn,
            "name": base,
            "input": f"wall1080_{idx:02d}.png",       # ComfyUI input/ 下的名字，喂 Agnes
            "output": f"{base}_4K_upscaled.png",       # 交付目录里的 4K 成品
        }
        manifest.append(entry)
        have = (os.path.exists(os.path.join(SR_OUT, entry["output"]))
                and os.path.exists(os.path.join(INPUT, entry["input"])))
        if have and not force:
            print(f"[{idx}/{len(files)}] {base}  已存在，跳过（--force 强制重跑）", flush=True)
            continue
        todo.append(entry)

    # 先落 manifest：中途被打断，下游也知道每张图叫什么
    mpath = os.path.join(SR_OUT, "manifest.json")
    json.dump(manifest, open(mpath, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"manifest -> {mpath}", flush=True)

    if not todo:
        print("\n全部已存在，无需处理", flush=True)
        sys.exit(0)

    wait_ready()
    for e in todo:
        idx, base = e["idx"], e["name"]
        ascii_name = f"wp{idx:02d}.png"
        src_path = os.path.join(SRC, e["source"])
        print(f"[{idx}/{len(files)}] {base}", flush=True)

        # 源图先归一到 1080x1920 再送 4x：1600x2848 直接 4x 出 6400x11392，
        # tiled_scale 的 tile 会被 OOM 一路砍到 128，单张跑十几分钟，不值得。
        with Image.open(src_path) as im:
            im.convert("RGB").resize((1080, 1920), Image.LANCZOS).save(
                os.path.join(INPUT, ascii_name), "PNG")

        sr4x = None
        try:
            sr4x = run_one(ascii_name)
            with Image.open(sr4x) as im:
                im = im.convert("RGB")
                for w, h in TARGETS:
                    out = im.resize((w, h), Image.LANCZOS)
                    dst = (os.path.join(INPUT, e["input"]) if w == 1080
                           else os.path.join(SR_OUT, e["output"]))
                    out.save(dst, "PNG", compress_level=6)
                    print(f"    -> {os.path.basename(dst)} {w}x{h} "
                          f"{os.path.getsize(dst)/1048576:.1f}MB", flush=True)
        finally:
            # 出错也要清干净，别在 input/ 和 output/ 留下大 png
            for p in (sr4x, os.path.join(INPUT, ascii_name)):
                if p and os.path.exists(p):
                    os.remove(p)
    print("\nall done", flush=True)
