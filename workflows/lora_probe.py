#!/usr/bin/env python
"""探测魔搭 API-Inference 通道是否真的应用 loras 参数。

四组固定 seed 对照：
  base          无触发词、不传 loras
  lora_only     无触发词、传 loras
  trigger_only  带触发词、不传 loras
  lora_trigger  带触发词、传 loras

判定：同 prompt 下传不传 loras 若逐像素相同，说明参数被服务端丢弃；
     触发词组之间的差异只来自提示词本身。

用法：python workflows/lora_probe.py [--seed 42] [--lora krea/Krea-2-LoRA-retroanime]
"""

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from modelscope_draw import (  # noqa: E402
    BASE_URL, MODELS, OUT_DIR, get_task, load_api_key, post_with_retry,
)

TRIGGER = "Purple retro anime style"
BASE_PROMPT = ("an anime girl with very long teal twin tails standing under blooming cherry "
               "blossom trees, vermilion torii gate behind her, warm backlight, medium shot")


def gen(prompt, lora, seed, api_key, tag):
    payload = {"model": MODELS["krea"], "prompt": prompt, "size": "1152x1536", "seed": seed}
    if lora:
        payload["loras"] = {lora: 1.0}
    print(f"[{tag}] 提交…", flush=True)
    r = post_with_retry(BASE_URL + "v1/images/generations", api_key, payload)
    tid = r["task_id"]
    for _ in range(200):
        d = get_task(api_key, tid)
        st = d.get("task_status")
        if st == "SUCCEED":
            url = (d.get("output_images") or [None])[0]
            out = OUT_DIR / f"probe_{tag}.png"
            with urllib.request.urlopen(url, timeout=300) as resp:
                out.write_bytes(resp.read())
            print(f"    {out.name}", flush=True)
            return out
        if st == "FAILED":
            raise RuntimeError(json.dumps(d, ensure_ascii=False)[:400])
        time.sleep(3)
    raise TimeoutError(tag)


def diff(a, b):
    ia = np.asarray(Image.open(a).convert("RGB")).astype(np.int16)
    ib = np.asarray(Image.open(b).convert("RGB")).astype(np.int16)
    if ia.shape != ib.shape:
        return f"尺寸不同 {ia.shape} vs {ib.shape}"
    d = np.abs(ia - ib)
    changed = (d.sum(axis=2) > 2).mean() * 100
    return (f"mean diff {d.mean():.3f}  max {d.max()}  "
            f"改动像素 {changed:.2f}%  md5 {hashlib.md5(ia.tobytes()).hexdigest()[:8]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--lora", default="krea/Krea-2-LoRA-retroanime")
    args = ap.parse_args()

    key = load_api_key(None)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    jobs = [
        ("base", BASE_PROMPT, None),
        ("lora_only", BASE_PROMPT, args.lora),
        ("trigger_only", f"{BASE_PROMPT}, {TRIGGER}", None),
        ("lora_trigger", f"{BASE_PROMPT}, {TRIGGER}", args.lora),
    ]
    paths = {}
    for tag, prompt, lora in jobs:
        paths[tag] = gen(prompt, lora, args.seed, key, tag)

    print("\n=== 像素对照（seed=%d, lora=%s）===" % (args.seed, args.lora))
    for a, b, why in [
        ("base", "lora_only", "传 loras 是否改变结果"),
        ("trigger_only", "lora_trigger", "带触发词时 loras 是否改变结果"),
        ("base", "trigger_only", "触发词本身的影响"),
    ]:
        print(f"{a:13s} vs {b:13s}  {diff(paths[a], paths[b])}   ← {why}")


if __name__ == "__main__":
    main()
