#!/usr/bin/env python
"""测试 Civitai「Light 6 in 1 光照技能包」LoRA 的六种光照触发词效果。

同一底模、同 seed、同 prompt，只换 LoRA 触发词，出 7 张（含无 LoRA 基线）。
用法：python workflows/test_light_lora.py [--lora light6in1v3.safetensors]
"""

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

SERVER = "http://127.0.0.1:8188"
ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "output" / "light_lora"

CKPT = "Counterfeit-V3.0_fix_fp16.safetensors"

BASE_PROMPT = ("1girl, solo, long pink hair, white dress, cherry blossom tree, "
               "petals, looking back, upper body, detailed face, soft smile")

TRIGGERS = [
    ("00_baseline", ""),
    ("01_cinematic", "cinematic_light"),
    ("02_soft", "soft_light"),
    ("03_studio", "studio_light"),
    ("04_dim", "dim_light"),
    ("05_natural", "natural_light"),
    ("06_bluered", "blue_and_red_light"),
]

NEGATIVE = "lowres, worst quality, bad anatomy, bad hands, text, watermark, extra fingers"


def build(prompt, lora, strength):
    nodes = {
        "1": {"class_type": "CheckpointLoaderSimple",
              "inputs": {"ckpt_name": CKPT}},
        "2": {"class_type": "CLIPTextEncode",
              "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode",
              "inputs": {"text": NEGATIVE, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage",
              "inputs": {"width": 512, "height": 768, "batch_size": 1}},
        "5": {"class_type": "KSampler",
              "inputs": {"seed": 42, "steps": 24, "cfg": 7.0,
                         "sampler_name": "dpmpp_2m", "scheduler": "karras",
                         "denoise": 1.0,
                         "model": ["1", 0], "positive": ["2", 0],
                         "negative": ["3", 0], "latent_image": ["4", 0]}},
        "6": {"class_type": "VAEDecode",
              "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage",
              "inputs": {"filename_prefix": "lightlora", "images": ["6", 0]}},
    }
    if lora:
        nodes["8"] = {"class_type": "LoraLoader",
                      "inputs": {"lora_name": lora,
                                 "strength_model": strength,
                                 "strength_clip": strength,
                                 "model": ["1", 0], "clip": ["1", 1]}}
        nodes["5"]["inputs"]["model"] = ["8", 0]
        nodes["2"]["inputs"]["clip"] = ["8", 1]
        nodes["3"]["inputs"]["clip"] = ["8", 1]
    return nodes


def submit(graph):
    body = json.dumps({"prompt": graph}).encode()
    req = urllib.request.Request(SERVER + "/prompt", data=body,
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))["prompt_id"]


def wait(prompt_id, timeout=300):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            h = json.load(urllib.request.urlopen(f"{SERVER}/history/{prompt_id}", timeout=10))
            if prompt_id in h:
                return h[prompt_id]["outputs"]
        except Exception:
            pass
        time.sleep(2)
    raise TimeoutError(prompt_id)


def fetch_image(outs):
    for node in outs.values():
        for img in node.get("images", []):
            q = urllib.parse.urlencode({"filename": img["filename"],
                                        "subfolder": img.get("subfolder", ""),
                                        "type": img.get("type", "output")})
            data = urllib.request.urlopen(f"{SERVER}/view?{q}", timeout=60).read()
            return data
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lora", default="light6in1v3.safetensors")
    ap.add_argument("--strength", type=float, default=0.8)
    ap.add_argument("--only", default="", help="只跑指定触发词，逗号分隔")
    ap.add_argument("--suffix", default="", help="输出文件名后缀")
    ap.add_argument("--trigger", default="", help="自定义触发词，配合 --tag 使用")
    ap.add_argument("--tag", default="custom", help="自定义触发词时的输出名")
    ap.add_argument("--no-trigger", action="store_true", help="LoRA 无触发词，只跑一次")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.no_trigger:
        picked = [(args.tag, "")]
    elif args.trigger:
        picked = [(args.tag, args.trigger)]
    else:
        picked = [t for t in TRIGGERS if not args.only or t[0] in args.only.split(",")]
    for tag, trig in picked:
        prompt = f"{BASE_PROMPT}, {trig}" if trig else BASE_PROMPT
        use_lora = args.lora if (trig or args.no_trigger) else ""
        graph = build(prompt, use_lora, args.strength)
        pid = submit(graph)
        outs = wait(pid)
        data = fetch_image(outs)
        dst = OUT_DIR / f"{tag}{args.suffix}.png"
        dst.write_bytes(data)
        print(f"[{tag}] {trig or '(no lora)'} @{args.strength} -> {dst.name}")


if __name__ == "__main__":
    main()
