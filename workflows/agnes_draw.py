#!/usr/bin/env python
"""Agnes 生图：参考图锚定角色 + 指定风格，云端直出。

和本地 chat_draw.py 的分工：
  chat_draw.py   本地 SD1.5 + LoRA，画风干净，但直出只有 51 万像素、手指这类结构缺陷无解
  agnes_draw.py  云端 Agnes Image，高分辨率直出，角色一致性靠「参考图 + 标签骨架」

Agnes 没有独立的角色参考 / 风格参考参数，一致性只能靠两件事硬拉：
  1. image 数组喂参考图（走图生图语义，不是身份锁）
  2. prompt 里把角色特征写死
风格同理，只能靠提示词描述，所以风格预设都刻意强调对比度与色彩分离。

用法：
    python workflows/agnes_draw.py --list
    python workflows/agnes_draw.py --ref ref.png --style cel --char "hu tao"
    python workflows/agnes_draw.py --ref ref.png --style "厚涂" --prompt "night street, lanterns"
    python workflows/agnes_draw.py --ref a.png --style cel --n 4 --size 1024x1536

API Key 优先读 workflows/.local_keys.json 的 agnes_api_key 字段，其次环境变量
AGNES_API_KEY，最后 --api-key 临时传入。
"""

import argparse
import base64
import io
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

API_URL = "https://api.agnes-ai.cn/v1/images/generations"
MODEL = "agnes-image-2.5-flash"
ROOT = Path(__file__).resolve().parent.parent
KEY_PATH = ROOT / "workflows" / ".local_keys.json"
PROFILE_PATH = ROOT / "workflows" / "characters.json"
OUT_DIR = ROOT / "output" / "agnes"

# 风格预设。Agnes 没有 style reference，只能靠文字描述，
# 所以每条都把「对比度 / 纯黑 / 无灰雾 / 线条锐利」写进去——这正是 GPT Image 2 缺的几项。
STYLES = {
    # 点名具体渲染方式才压得住模型先验。泛泛写 "clean anime style"，模型会直接回到大圆眼 + 粗眉，
    # 跟参考图（游戏立绘）差很远 —— 实测差别很大，别偷懒。
    "原神": "Genshin Impact official character art style, soft layered cel shading, "
            "crisp dark-teal lineart, layered hair highlights with distinct light bands, "
            "cool pale skin with gentle gradient shading",
    "cel": "clean cel-shaded anime illustration, crisp sharp lineart, flat vivid saturated colors, "
           "strong contrast, pure deep blacks, no haze, no film grain, no blur, no muddy colors",
    "厚涂": "thick-paint anime illustration, rich saturated colors, visible painterly brushwork, "
            "deep contrast, pure deep blacks, no haze, no muddy grays",
    "水彩": "soft watercolor anime illustration, translucent washes, clean lineart, "
            "luminous vivid colors, crisp edges, no muddy grays",
    "新海诚": "Makoto Shinkai style anime art, luminous saturated colors, dramatic contrast, "
              "crisp detailed scenery, clean edges, no haze",
}

# 实测最有效的一致性约束，缺一不可：
#   1. 声明「保持参考图里这个角色」—— 不声明，模型按自己的先验重画，人物直接走形
#   2. 声明「沿用参考图的画风」—— 画风不提，跨画风（游戏 CG → TV 动画）会连五官一起改
# 具体画风描述放在 STYLES 里（泛泛的词压不住模型先验）。
KEEP = ("the exact same character as the reference image, identical face and eye shape, "
        "identical hairstyle and outfit, same art style as the reference image")


def load_api_key(explicit):
    key = explicit
    if not key and KEY_PATH.exists():
        key = json.loads(KEY_PATH.read_text(encoding="utf-8")).get("agnes_api_key")
    if not key:
        key = os.environ.get("AGNES_API_KEY")
    if not key:
        raise SystemExit("缺少 API Key：配置 workflows/.local_keys.json，或用 --api-key 传入")
    return key


def crop_to_ratio(img, ratio, cx=0.5):
    """把参考图裁成目标宽高比。

    不裁的话 Agnes 会把整张参考图非等比拉伸去填满输出画布 —— 横版参考图配竖版输出，
    人物会被直接拉长变形（实测脸窄了近一半）。人物不居中时用 cx 调横向位置。
    """
    w, h = img.size
    if abs(h / w - ratio) < 0.01:
        return img
    if h / w < ratio:                       # 比目标宽，裁左右
        tw = round(h / ratio)
        left = round(min(max(w * cx - tw / 2, 0), w - tw))
        return img.crop((left, 0, left + tw, h))
    th = round(w * ratio)                   # 比目标高，裁上下
    top = round(min(max((h - th) / 2, 0), h - th))
    return img.crop((0, top, w, top + th))


def to_data_uri(path, ratio, crop_x, crop):
    """读参考图 → 裁成目标比例 → base64 Data URI（image 参数只收公网 URL 或 Data URI）。"""
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"参考图不存在：{p}")
    img = Image.open(p).convert("RGB")
    if crop:
        img = crop_to_ratio(img, ratio, crop_x)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}"


def post_json(payload, api_key, timeout=600, retries=4):
    """队列满（503）和限流（429）是可恢复的，退避重试；其余错误直接抛。"""
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            if exc.code in (429, 503) and attempt < retries - 1:
                wait = 10 * (attempt + 1)
                print(f"    {exc.code} 队列繁忙，{wait}s 后重试", flush=True)
                time.sleep(wait)
                continue
            raise SystemExit(f"Agnes API {exc.code}：{body[:600]}")


def save_image(item, out_path):
    if item.get("b64_json"):
        out_path.write_bytes(base64.b64decode(item["b64_json"]))
    elif item.get("url"):
        with urllib.request.urlopen(item["url"], timeout=300) as resp:
            out_path.write_bytes(resp.read())
    else:
        raise SystemExit(f"返回里既没有 url 也没有 b64_json：{item}")
    return out_path


def load_profiles():
    if not PROFILE_PATH.exists():
        return {}
    return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))


def find_profile(profiles, name):
    key = name.strip().lower()
    for k, v in profiles.items():
        if k.lower() == key or v.get("display", "") == name.strip():
            return k, v
    hits = [k for k in profiles if key in k.lower()]
    if len(hits) == 1:
        return hits[0], profiles[hits[0]]
    raise SystemExit(f"没找到角色「{name}」"
                     + (f"，是不是想找：{', '.join(hits)}" if hits else "，用 --list 看全部"))


def build_prompt(keep, style_text, char_tags, scene):
    # 顺序有讲究：先声明「保持同一角色」，再定风格，角色标签居中锁外观，场景垫后。
    return ", ".join(p for p in (KEEP if keep else "", style_text, char_tags, scene) if p)


def main():
    ap = argparse.ArgumentParser(description="Agnes 生图：参考图锚定角色 + 指定风格")
    ap.add_argument("--ref", help="参考图路径，多张用逗号分隔（最多 3 张不额外计费）")
    ap.add_argument("--style", default="原神", help="风格名（见 --list）或自定义英文描述")
    ap.add_argument("--char", help="角色名，复用 characters.json 的标签骨架")
    ap.add_argument("--prompt", default="", help="额外场景描述，英文")
    ap.add_argument("--keep", action=argparse.BooleanOptionalAction, default=True,
                    help="前置「保持同一角色 + 同一画风」约束，默认开启；要换画风或大改构图用 --no-keep")
    ap.add_argument("--crop", action=argparse.BooleanOptionalAction, default=True,
                    help="把参考图裁成输出比例，默认开启；关掉会让 Agnes 拉伸参考图，人物变形")
    ap.add_argument("--crop-x", type=float, default=0.5,
                    help="参考图横向裁切位置 0~1，人物不居中时调它，默认 0.5")
    ap.add_argument("--size", default="1024x1536", help="如 1024x1536 / 1024x1024 / 768x1024")
    ap.add_argument("--n", type=int, default=1, help="出图张数")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--api-key", help="临时指定 key，优先于环境变量")
    ap.add_argument("--list", action="store_true", help="列出角色与风格预设")
    args = ap.parse_args()

    profiles = load_profiles()

    if args.list:
        print("风格预设（也可直接写英文描述）：")
        for name in STYLES:
            print(f"  {name}")
        print(f"\n角色（{len(profiles)} 个，来自 characters.json）：")
        for key, p in profiles.items():
            print(f"  {p.get('display', key):<10} {key}")
        return

    if not args.ref:
        raise SystemExit("要给参考图：--ref ref.png，或加 --list 看可选角色与风格")

    style_text = STYLES.get(args.style, args.style)
    char_tags = ""
    if args.char:
        _, profile = find_profile(profiles, args.char)
        char_tags = profile["tags"]

    prompt = build_prompt(args.keep, style_text, char_tags, args.prompt)

    try:
        rw, rh = (int(v) for v in args.size.lower().split("x"))
    except ValueError:
        raise SystemExit(f"--size 要写成 宽x高（如 1080x1920），收到：{args.size}")
    refs = [to_data_uri(p.strip(), rh / rw, args.crop_x, args.crop)
            for p in args.ref.split(",") if p.strip()]
    api_key = load_api_key(args.api_key)

    print(f"风格 {args.style}")
    print(f"角色 {args.char or '(未指定，仅靠参考图)'}")
    print(f"场景 {args.prompt or '(未指定)'}")
    print(f"参考图 {len(refs)} 张  {args.size}  共 {args.n} 张"
          f"{'（已裁成同比例）' if args.crop else '（未裁，会被拉伸）'}\n")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    slug = (args.char or "ref").replace(" ", "_")
    style_tag = "".join(c if c.isalnum() or c in "-_" else "_" for c in args.style)[:20]
    # 带上毫秒：并发跑两组时秒级时间戳会撞，后写的直接覆盖前一张
    stamp = time.strftime("%m%d_%H%M%S") + f"{time.time_ns() // 1_000_000 % 1000:03d}"
    done, failed = [], []

    for i in range(args.n):
        payload = {
            "model": args.model,
            "prompt": prompt,
            "size": args.size,
            "image": refs,
        }
        print(f"[{i + 1}/{args.n}] 请求中…", end="", flush=True)
        try:
            result = post_json(payload, api_key)
            items = result.get("data") or []
            if not items:
                raise RuntimeError(f"返回里没有 data：{json.dumps(result, ensure_ascii=False)[:300]}")
            out_path = OUT_DIR / f"{slug}_{style_tag}_{stamp}_{i + 1:02d}.png"
            save_image(items[0], out_path)
            print(f"  {out_path.relative_to(ROOT)}")
            done.append(out_path)
        except SystemExit as exc:
            print(f"  失败：{exc}")
            failed.append(i + 1)
            if args.n == 1:
                raise
        except Exception as exc:
            print(f"  失败：{type(exc).__name__}: {str(exc)[:200]}")
            failed.append(i + 1)

    print(f"\n完成 {len(done)} 张，失败 {len(failed)} 张")
    for p in done:
        print("  ", p)


if __name__ == "__main__":
    main()
