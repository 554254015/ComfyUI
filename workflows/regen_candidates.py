#!/usr/bin/env python
"""给某张图按不同 seed 生成多个候选，供人眼挑选。

验证脚本只能抓日夜漂移和结构变化，抓不到「眼睛画歪了」这类局部缺陷，
所以这类问题只能靠多出几个种子让人挑。

用法：
    python workflows/regen_candidates.py --image 奥黛塔1.png --seeds 11 22 33
"""

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")

import batch_live_wallpaper as B


def main():
    parser = argparse.ArgumentParser(description="多 seed 生成候选")
    parser.add_argument("--image", required=True, help="input/ 下的图片名")
    parser.add_argument("--seeds", type=int, nargs="+", default=[11, 22, 33])
    parser.add_argument("--seconds", type=int, default=4)
    parser.add_argument("--prompt", default="", help="覆盖工作流里的提示词")
    parser.add_argument("--cooldown", type=int, default=20,
                        help="每次生成后的冷却秒数，躲 Agnes 限流")
    args = parser.parse_args()

    cfg = B.load_config()
    cfg["seconds"] = args.seconds
    if args.prompt:
        cfg["prompt"] = args.prompt

    stem = Path(args.image).stem
    out_dir = B.WALLPAPER_DIR / "_candidates"
    out_dir.mkdir(parents=True, exist_ok=True)

    for seed in args.seeds:
        cfg["seed"] = seed
        print(f"\n=== seed={seed} ===", flush=True)
        try:
            tmp = B.run_one(cfg, args.image)
        except Exception as exc:
            print(f"  失败：{str(exc)[:160]}", flush=True)
            if "429" in str(exc):
                print("  限流，冷却 90s", flush=True)
                time.sleep(90)
            continue

        dst = out_dir / f"{stem}_seed{seed}.mp4"
        os.replace(str(tmp), str(dst))
        print(f"  → {dst.name}  {dst.stat().st_size / 1024 / 1024:.1f} MB", flush=True)

        worst, problems, severity, swing = B.verify_video(dst, B.INPUT_DIR / args.image)
        print(f"  验证 [{severity}] 摆幅={swing:.2f}x 问题={', '.join(problems) if problems else '无'}",
              flush=True)
        time.sleep(args.cooldown)

    print(f"\n候选目录：{out_dir}")


if __name__ == "__main__":
    main()
