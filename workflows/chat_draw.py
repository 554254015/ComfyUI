#!/usr/bin/env python
"""对话式绘图：角色一致性文生图（本地 SD1.5 + 角色 LoRA）。

人物一致性靠三件事叠加，**都与 seed 无关**：
  1. 角色 LoRA —— 决定五官与画风，最强的一环（原神已有全角色 LoRA）
  2. 角色标签骨架 —— 发色/瞳色/发型/服装等固定标签，每次原样带上
  3. 固定负面提示词 —— 避免缺陷方向漂移
seed 只影响构图（姿势/视角/背景布局），不影响长相，所以默认随机以保留多样性；
要复现某一张时用 --seed 指定。

角色档案在 workflows/characters.json，一个角色一条，可自行增删改。
星铁角色目前没有 SD1.5 的 LoRA，档案里只用 danbooru 标签兜底，还原度弱于原神。

--scene 只收英文 danbooru 标签（SD1.5 不认中文）。

用法：
    python workflows/chat_draw.py --list
    python workflows/chat_draw.py --char "hu tao" --scene "night, lantern rite, fireworks"
    python workflows/chat_draw.py --char "raiden shogun" --scene "..." --seed 12345
    python workflows/chat_draw.py --char "kafka" --scene "..." --count 4
"""

import argparse
import json
import random
import time
import urllib.request
from pathlib import Path

COMFY = "http://127.0.0.1:8188"
ROOT = Path(__file__).resolve().parent.parent
PROFILE_PATH = ROOT / "workflows" / "characters.json"
OUTPUT_DIR = ROOT / "output"

QUALITY = "masterpiece, best quality, absurdres"
NEGATIVE = (
    "lowres, bad anatomy, bad proportions, bad hands, malformed hands, "
    "fused fingers, extra fingers, missing fingers, extra digit, fewer digits, "
    "extra limbs, missing limbs, mutated hands, text, error, cropped, "
    "worst quality, low quality, normal quality, jpeg artifacts, "
    "signature, watermark, username, blurry, artist name, nsfw"
)


def request(url, payload=None, timeout=60):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_profiles():
    if not PROFILE_PATH.exists():
        raise SystemExit(f"角色档案不存在：{PROFILE_PATH}")
    return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))


def find_profile(profiles, name):
    """角色名匹配，大小写与空格不敏感。"""
    key = name.strip().lower()
    for k, v in profiles.items():
        if k.lower() == key or v.get("display", "") == name.strip():
            return k, v
    hits = [k for k in profiles if key in k.lower()]
    if len(hits) == 1:
        return hits[0], profiles[hits[0]]
    raise SystemExit(f"没找到角色「{name}」"
                     + (f"，是不是想找：{', '.join(hits)}" if hits else "，用 --list 看全部"))


def build_graph(profile, scene, args, seed):
    """SD1.5 文生图 API 图：Checkpoint → [LoRA] → CLIP×2 → KSampler → VAEDecode → SaveImage。"""
    positive = ", ".join(p for p in (QUALITY, profile["tags"], scene) if p)
    graph = {
        "1": {"class_type": "CheckpointLoaderSimple",
              "inputs": {"ckpt_name": args.ckpt}},
        "3": {"class_type": "CLIPTextEncode",
              "inputs": {"text": positive, "clip": ["1", 1]}},
        "4": {"class_type": "CLIPTextEncode",
              "inputs": {"text": profile.get("negative", NEGATIVE), "clip": ["1", 1]}},
        "5": {"class_type": "EmptyLatentImage",
              "inputs": {"width": args.width, "height": args.height, "batch_size": 1}},
        "6": {"class_type": "KSampler",
              "inputs": {"seed": seed, "steps": args.steps, "cfg": args.cfg,
                         "sampler_name": args.sampler, "scheduler": "karras",
                         "denoise": 1.0,
                         "model": ["1", 0], "positive": ["3", 0],
                         "negative": ["4", 0], "latent_image": ["5", 0]}},
        "7": {"class_type": "VAEDecode",
              "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveImage",
              "inputs": {"images": ["7", 0], "filename_prefix": f"draw/{args.slug}"}},
    }

    # hires fix：潜空间放大后二次采样，把放大过程中丢掉的细节补回来
    if args.hires > 1.0:
        graph["9"] = {"class_type": "LatentUpscaleBy",
                      "inputs": {"samples": ["6", 0], "upscale_method": "bislerp",
                                 "scale_by": args.hires}}
        graph["10"] = {"class_type": "KSampler",
                       "inputs": {"seed": seed, "steps": args.hires_steps,
                                  "cfg": args.cfg, "sampler_name": args.sampler,
                                  "scheduler": "karras", "denoise": args.hires_denoise,
                                  "model": graph["6"]["inputs"]["model"],
                                  "positive": ["3", 0], "negative": ["4", 0],
                                  "latent_image": ["9", 0]}}
        graph["7"]["inputs"]["samples"] = ["10", 0]

    lora = profile.get("lora")
    if lora:
        weight = args.lora_weight if args.lora_weight is not None \
            else profile.get("lora_weight", 0.8)
        graph["2"] = {"class_type": "LoraLoader",
                      "inputs": {"lora_name": lora, "strength_model": weight,
                                 "strength_clip": weight,
                                 "model": ["1", 0], "clip": ["1", 1]}}
        graph["3"]["inputs"]["clip"] = ["2", 1]
        graph["4"]["inputs"]["clip"] = ["2", 1]
        graph["6"]["inputs"]["model"] = ["2", 0]
    return graph


def wait_done(prompt_id, timeout=600, interval=2):
    start = time.time()
    grace = 30  # 提交后先给一段时间让它真正进入队列
    while time.time() - start < timeout:
        history = request(f"{COMFY}/history/{prompt_id}", timeout=30)
        item = history.get(prompt_id)
        if item and item.get("status", {}).get("completed"):
            return item["status"], item

        elapsed = time.time() - start
        if elapsed > grace:
            queue = request(f"{COMFY}/queue", timeout=15)
            running = {str(x[1]) for x in queue.get("queue_running", [])}
            pending = {str(x[1]) for x in queue.get("queue_pending", [])}
            if prompt_id not in running and prompt_id not in pending:
                raise RuntimeError(f"任务 {prompt_id} 既不在队列也不在历史，判定失败")

        print(f"    出图中 {int(elapsed)}s", end="\r", flush=True)
        time.sleep(interval)
    raise TimeoutError(f"任务 {prompt_id} 超过 {timeout}s 未完成")


def error_text(status):
    for _, msg in status.get("messages", []):
        if isinstance(msg, dict):
            detail = msg.get("exception_message")
            if detail:
                return f"{msg.get('exception_type', 'Error')}: {detail}"
    return json.dumps(status, ensure_ascii=False)[:400]


def run_one(profile, scene, args, seed):
    """出图一张，返回落盘的 PNG 路径。"""
    graph = build_graph(profile, scene, args, seed)
    res = request(f"{COMFY}/prompt", {"prompt": graph, "client_id": "chat-draw"},
                  timeout=60)
    prompt_id = res.get("prompt_id")
    if not prompt_id:
        raise RuntimeError(f"提交失败：{res}")

    status, item = wait_done(prompt_id, timeout=args.timeout)
    if status.get("status_str") != "success":
        raise RuntimeError(error_text(status))

    images = item.get("outputs", {}).get("8", {}).get("images") or []
    if not images:
        raise RuntimeError("任务显示成功，但没有任何输出图片")
    info = images[0]
    path = OUTPUT_DIR / info.get("subfolder", "") / info["filename"]
    print(f"    {path.relative_to(ROOT)}")
    return path


def main():
    ap = argparse.ArgumentParser(description="角色一致性文生图（本地 SD1.5）")
    ap.add_argument("--char", help="角色名，见 --list")
    ap.add_argument("--scene", default="", help="场景标签，英文 danbooru 风格")
    ap.add_argument("--list", action="store_true", help="列出全部角色档案")
    ap.add_argument("--seed", type=int, help="固定种子以复现构图；默认随机")
    ap.add_argument("--count", type=int, default=1, help="出图张数，每张换 seed")
    ap.add_argument("--ckpt", default="Counterfeit-V3.0_fix_fp16.safetensors",
                    help="models/checkpoints/ 下的底模")
    ap.add_argument("--lora-weight", type=float, help="覆盖档案里的 LoRA 权重")
    ap.add_argument("--width", type=int, default=512)
    ap.add_argument("--height", type=int, default=896, help="默认 512x896 即 9:16 竖版")
    ap.add_argument("--steps", type=int, default=28)
    ap.add_argument("--cfg", type=float, default=7.0)
    ap.add_argument("--sampler", default="dpmpp_2m")
    ap.add_argument("--hires", type=float, default=1.0,
                    help="hires fix 放大倍数，>1 启用（如 1.5）；4G 卡建议 ≤1.5")
    ap.add_argument("--hires-denoise", type=float, default=0.45,
                    help="hires 二次采样重绘幅度")
    ap.add_argument("--hires-steps", type=int, default=20,
                    help="hires 二次采样步数")
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()

    profiles = load_profiles()

    if args.list:
        print(f"共 {len(profiles)} 个角色（{PROFILE_PATH.relative_to(ROOT)}）\n")
        for key, p in profiles.items():
            lora = "LoRA" if p.get("lora") else "仅标签"
            print(f"  {p.get('display', key):<10} {key:<24} [{lora}]")
        return

    if not args.char:
        raise SystemExit("要出图请给 --char，或加 --list 看角色清单")

    key, profile = find_profile(profiles, args.char)
    args.slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)

    base_seed = args.seed if args.seed is not None else random.randint(0, 2**31 - 1)
    print(f"角色 {profile.get('display', key)}（{key}）"
          f"{'  + ' + profile['lora'] if profile.get('lora') else '  [无 LoRA]'}")
    print(f"场景 {args.scene or '(未指定)'}")
    hires = f"  hires ×{args.hires}" if args.hires > 1.0 else ""
    print(f"规格 {args.width}x{args.height}  {args.steps} 步  cfg {args.cfg}"
          f"{hires}  共 {args.count} 张\n")

    done, failed = [], []
    for i in range(args.count):
        seed = base_seed + i
        print(f"[{i + 1}/{args.count}] seed {seed}")
        try:
            done.append(run_one(profile, args.scene, args, seed))
        except Exception as exc:
            print(f"    失败：{type(exc).__name__}: {str(exc)[:200]}", flush=True)
            failed.append(seed)

    print(f"\n完成 {len(done)} 张，失败 {len(failed)} 张")
    for p in done:
        print("  ", p)
    if failed:
        print("失败 seed：", failed)


if __name__ == "__main__":
    main()
