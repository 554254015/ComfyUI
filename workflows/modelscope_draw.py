#!/usr/bin/env python
"""魔搭 API-Inference 生图：出图直接落盘，供 image_upscale.py 超分。

与 custom_nodes/modelscope_inference 的节点功能相同，但不经过 ComfyUI：
本脚本直接写 output/modelscope/，那条路更适合命令行批量跑壁纸管线。

尺寸硬边界：宽高各 [64, 2048]，不要求 16 倍数（实测 1000x1001 可出图）。
9:16 满尺寸壁纸请写 1152x2048，再交给 image_upscale.py 拉到 2161x3840。

用法：
    python workflows/modelscope_draw.py --list
    python workflows/modelscope_draw.py --prompt "一只柴犬" --model qwen
    python workflows/modelscope_draw.py --char "hu tao" --style 原神 --prompt "snow street"
    python workflows/modelscope_draw.py --ref ref.png --prompt "给角色戴生日帽" --model qwen
    python workflows/modelscope_draw.py --prompt "海报" --model moss --layout draft.json --size 1024x1024

API Key 优先读 workflows/.local_keys.json 的 modelscope 字段，其次环境变量
MODELSCOPE_API_KEY，最后 --api-key 临时传入。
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

BASE_URL = "https://api-inference.modelscope.cn/"
ROOT = Path(__file__).resolve().parent.parent
PROFILE_PATH = ROOT / "workflows" / "characters.json"
KEY_PATH = ROOT / "workflows" / ".local_keys.json"
OUT_DIR = ROOT / "output" / "modelscope"

MODELS = {
    "qwen": "Qwen/Qwen-Image-2.1-Turbo",
    "krea": "krea/Krea-2-Turbo",
    "h3": "MiniMax/MiniMax-H3-Image",
    "moss": "openmoss/MOSS-Image-SFT",
}
TEXT_ONLY = {"moss"}

STYLES = {
    "原神": "Genshin Impact official character art style, soft layered cel shading, "
            "crisp dark-teal lineart, layered hair highlights with distinct light bands, "
            "cool pale skin with gentle gradient shading",
    "cel": "clean cel-shaded anime illustration, crisp sharp lineart, flat vivid saturated colors, "
           "strong contrast, pure deep blacks, no haze, no film grain, no muddy colors",
    "厚涂": "thick-paint anime illustration, rich saturated colors, visible painterly brushwork, "
            "deep contrast, pure deep blacks, no haze, no muddy grays",
    "水彩": "soft watercolor anime illustration, translucent washes, clean lineart, "
            "luminous vivid colors, crisp edges, no muddy grays",
    "新海诚": "Makoto Shinkai style anime art, luminous saturated colors, dramatic contrast, "
              "crisp detailed scenery, clean edges, no haze",
}

# 定稿预设：完整主体描述，配 --style "" 用（不要再叠风格词）。
# n4 = 海边少女/厚涂光影，dmgy LoRA w=0.8 + high key 提亮。实测亮度 128.6 / 饱和 0.298。
PROMPTS = {
    "n4": "masterpiece, best quality, 1girl, solo, upper body, looking at viewer, "
          "delicate facial features, detailed eyes, long dark brown wavy hair, loose bangs, "
          "windblown hair strands, faded apricot linen shirt, white camisole, "
          "light blue denim jeans, seaside, bright sky, distant hills, cinematic lighting, "
          "floating dust motes, soft high key lighting, even bright illumination",
    # n4 + 中文 CG 画风锚点。实测纹理 Lap 71.24→62.3（-12.5%），厚涂笔触转 3D CG 渲染：
    # 亚麻经纬、牛仔水洗、发丝分束都出来了。放句尾比放句首保留更多环境信息。
    "n4cg": "masterpiece, best quality, 1girl, solo, upper body, looking at viewer, "
            "delicate facial features, detailed eyes, long dark brown wavy hair, loose bangs, "
            "windblown hair strands, faded apricot linen shirt, white camisole, "
            "light blue denim jeans, seaside, bright sky, distant hills, cinematic lighting, "
            "floating dust motes, soft high key lighting, even bright illumination, "
            "电影级日系半写实3D CG 动画静止帧 半写实风格化CG角色",
    # n5 = 知更鸟（Robin）/深暖色侧逆光，必须配角色参考图。LoRA 三件套各 0.35：
    # Ink（锁脸）+ 原神立绘（画风）+ teal-gold（青金侧光）。去掉彩虹瞳/亮红眼线/光斑，
    # 用深暖棕背景 + 右侧金色轮廓光压 AI 感。实测 seed 12345 复现 MD5 见 docs 配方卡。
    "n5": "same character as the reference images, identical face, 1girl, teenage girl, 17 years old, "
          "youthful face, slim cheeks, gentle closed-mouth smile, looking at viewer, "
          "pale lavender periwinkle hair, layered medium-length wavy hair, side-swept bangs, "
          "small white star hair clip, large white feathered wing hair ornaments on both sides of head, "
          "thin gold halo ring behind head, almond-shaped eyes, teal green irises, "
          "four-pointed star-shaped pupils, soft gold eyeliner, small pink star mark under eye, "
          "slim face, slender neck, blue and purple ornate dress with gold star-shaped collar, "
          "pearl necklace, warm golden rim light from the right, dark warm brown background, "
          "soft directional lighting, gentle shadow on the left side of her face, matte skin, "
          "subtle skin shading, painterly anime illustration, crisp clean lineart, cel shading, "
          "muted natural colors, cinematic lighting",
}


def load_api_key(explicit):
    key = explicit
    if not key and KEY_PATH.exists():
        keys = json.loads(KEY_PATH.read_text(encoding="utf-8"))
        key = keys.get("modelscope")
    if not key:
        key = os.environ.get("MODELSCOPE_API_KEY")
    if not key:
        raise SystemExit("缺少 API Key：配置 workflows/.local_keys.json，或用 --api-key 传入")
    return key


def headers(key, task=False):
    h = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if task:
        h["X-ModelScope-Task-Type"] = "image_generation"
    return h


def post_with_retry(url, key, payload, extra=None, retries=5):
    """429 退避重试。不要加 X-ModelScope-Async-Mode，会把请求导向计费端点报 400。"""
    h = headers(key)
    h.update(extra or {})
    req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers=h)
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            if exc.code == 429 and attempt < retries - 1:
                wait = 5 * (attempt + 1)
                print(f"    429 限流，{wait}s 后重试", flush=True)
                time.sleep(wait)
                continue
            if "pricing endpoint" in body:
                raise SystemExit(
                    "魔搭账号当前无法走免费推理通道（服务端要求计费参数）。"
                    "检查：1) 今日免费额度/魔粒是否耗尽；2) 账号是否实名并绑定阿里云；"
                    "3) 换一个 SDK Token 重试。原始返回：" + body[:300])
            raise SystemExit(f"魔搭 API {exc.code}：{body[:600]}")


def get_task(key, task_id):
    req = urllib.request.Request(BASE_URL + f"v1/tasks/{task_id}", headers=headers(key, task=True))
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def to_data_uri(path, max_dim):
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"参考图不存在：{p}")
    img = Image.open(p).convert("RGB")
    if max(img.size) > max_dim:
        ratio = max_dim / max(img.size)
        img = img.resize((round(img.width * ratio), round(img.height * ratio)),
                         Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}"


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


def main():
    ap = argparse.ArgumentParser(description="魔搭 API 生图，落盘供超分管线使用")
    ap.add_argument("--prompt", default="", help="提示词；--layout 时为空即可")
    ap.add_argument("--preset", choices=list(PROMPTS), help="提示词预设（完整主体描述，配 --style \"\" 用）")
    ap.add_argument("--model", default="qwen", choices=list(MODELS), help="模型简称")
    ap.add_argument("--char", help="角色名，复用 characters.json 的标签骨架")
    ap.add_argument("--style", default="原神", help="风格名（见 --list）或自定义英文描述")
    ap.add_argument("--ref", help="参考图路径，多张逗号分隔；qwen/krea/h3 支持，moss 不支持")
    ap.add_argument("--layout", help="MOSS Layout 草稿 JSON 文件（走 prompt enhancer 编译后的结果）")
    ap.add_argument("--size", default="1152x2048", help="宽x高，各 64~2048；默认竖屏 9:16")
    ap.add_argument("--seed", type=int, default=0, help="0 表示不指定")
    ap.add_argument("--lora", default="", help="LoRA 模型 ID，多个逗号分隔，权重均分（实测 API 通道已生效）")
    ap.add_argument("--lora-weight", type=float, default=None,
                    help="LoRA 权重，默认多个均分 1.0/n。实测亮度随权重单调下降："
                         "w=0.65→135.4、0.8→123.2、1.0→114.6，压亮度前先降权重")
    ap.add_argument("--negative", default="", help="负向提示词")
    ap.add_argument("--n", type=int, default=1, help="出图张数，串行提交")
    ap.add_argument("--timeout", type=int, default=600, help="单张任务轮询超时（秒）")
    ap.add_argument("--api-key", help="临时指定 key，优先于环境变量")
    ap.add_argument("--list", action="store_true", help="列出模型与风格预设")
    args = ap.parse_args()

    profiles = load_profiles()
    if args.list:
        print("模型（--model）：")
        for k, v in MODELS.items():
            print(f"  {k:<6} {v}{'  (仅文生图)' if k in TEXT_ONLY else ''}")
        print("\n风格（--style，也可直接写英文描述）：")
        for name in STYLES:
            print(f"  {name}")
        print("\n提示词预设（--preset，完整主体描述，配 --style \"\" 用）：")
        for name in PROMPTS:
            print(f"  {name}")
        print(f"\n角色（{len(profiles)} 个）：")
        for key, p in profiles.items():
            print(f"  {p.get('display', key):<10} {key}")
        return

    if args.model in TEXT_ONLY and args.ref:
        raise SystemExit(f"{args.model} 仅支持文生图，不能传 --ref")
    if args.layout and args.model != "moss":
        raise SystemExit("--layout 只有 moss 支持")

    size_error = None
    try:
        w, h = (int(v) for v in args.size.lower().split("x"))
        if not (64 <= w <= 2048 and 64 <= h <= 2048):
            size_error = "宽高必须各在 64~2048"
    except ValueError:
        size_error = "--size 要写成 宽x高（如 1152x2048）"
    if size_error:
        raise SystemExit(size_error)

    prompt = args.prompt or (PROMPTS.get(args.preset, "") if args.preset else "")
    if args.layout:
        prompt = Path(args.layout).read_text(encoding="utf-8").strip()
    char_tags = ""
    if args.char:
        _, profile = find_profile(profiles, args.char)
        char_tags = profile["tags"]
    style_text = STYLES.get(args.style, args.style)
    parts = [style_text, char_tags, prompt]
    prompt = ", ".join(p.strip() for p in parts if p and p.strip())

    refs = [to_data_uri(p.strip(), 1280) for p in args.ref.split(",") if p.strip()] if args.ref else []
    loras = [x.strip() for x in args.lora.split(",") if x.strip()]
    api_key = load_api_key(args.api_key)

    print(f"模型 {args.model}  {args.size}  共 {args.n} 张")
    print(f"提示词 {prompt[:160]}{'...' if len(prompt) > 160 else ''}")
    print(f"参考图 {len(refs)} 张\n")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%m%d_%H%M%S") + f"{time.time_ns() // 1_000_000 % 1000:03d}"
    slug = (args.char or args.model).replace(" ", "_")
    done, failed = [], []

    for i in range(args.n):
        payload = {
            "model": MODELS[args.model],
            "prompt": prompt,
            "size": args.size,
        }
        if args.seed > 0:
            payload["seed"] = args.seed
        if args.negative.strip():
            payload["negative_prompt"] = args.negative.strip()
        if refs:
            payload["image_url"] = refs
        if loras:
            weight = args.lora_weight if args.lora_weight is not None else round(1.0 / len(loras), 3)
            payload["loras"] = {lid: weight for lid in loras}

        print(f"[{i + 1}/{args.n}] 提交任务…", flush=True)
        try:
            result = post_with_retry(BASE_URL + "v1/images/generations", api_key, payload)
            task_id = result["task_id"]
            deadline = time.time() + args.timeout
            image_urls = None
            while time.time() < deadline:
                data = get_task(api_key, task_id)
                status = data.get("task_status")
                if status == "SUCCEED":
                    image_urls = data.get("output_images") or []
                    break
                if status == "FAILED":
                    raise RuntimeError(f"任务失败：{json.dumps(data, ensure_ascii=False)[:300]}")
                time.sleep(3)
            if not image_urls:
                raise TimeoutError(f"任务 {task_id} 超时（{args.timeout}s）")

            out_path = OUT_DIR / f"{slug}_{stamp}_{i + 1:02d}.png"
            with urllib.request.urlopen(image_urls[0], timeout=300) as resp:
                out_path.write_bytes(resp.read())
            print(f"    {out_path.relative_to(ROOT)}")
            done.append(out_path)
        except (SystemExit, Exception) as exc:
            print(f"    失败：{type(exc).__name__}: {str(exc)[:200]}")
            failed.append(i + 1)

    print(f"\n完成 {len(done)} 张，失败 {len(failed)} 张")
    for p in done:
        print("  ", p)


if __name__ == "__main__":
    main()
