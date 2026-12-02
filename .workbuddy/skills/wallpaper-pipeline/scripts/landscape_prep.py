"""横版壁纸首帧准备：4x 成品 -> Agnes 4:3 首帧，并写横版 manifest。

横版源图是 4:3（1472×1104），4x 成品 5888×4416 已经存在，不需要再走 ComfyUI 超分。
这里只把它们缩成 Agnes 吃得的尺寸放进 input/，顺带写 manifest 供批量脚本按名字对图。

用法: python landscape_prep.py [--src=DIR] [--size=1920x1440]
"""
import os, sys, json

from PIL import Image

INPUT = r"D:\space\ComfyUI\input"
SR_OUT = r"E:\doc\Picture\壁纸\GPTImage2\重绘超分后的图片"
MANIFEST = os.path.join(SR_OUT, "manifest_landscape.json")
SIZE = (1920, 1440)      # 4:3，Agnes 会自己降到 720P


def main():
    global SIZE
    src_dir = SR_OUT
    for a in sys.argv[1:]:
        if a.startswith("--src="):
            src_dir = a.split("=", 1)[1]
        elif a.startswith("--size="):
            SIZE = tuple(int(x) for x in a.split("=", 1)[1].lower().split("x"))

    # 横版成品的命名后缀是 _4x.png，竖版是 _4K_upscaled.png，按后缀分开
    files = sorted(f for f in os.listdir(src_dir) if f.lower().endswith("_4x.png"))
    if not files:
        raise SystemExit(f"{src_dir} 里没有 *_4x.png 横版成品")

    os.makedirs(INPUT, exist_ok=True)
    manifest = []
    for idx, fn in enumerate(files, 1):
        # 去掉 _4x 后缀，name 才能和 prompts_landscape.json 里的名字对上
        base = os.path.splitext(fn)[0][:-3]
        input_name = f"land_{idx:02d}.png"
        with Image.open(os.path.join(src_dir, fn)) as im:
            im = im.convert("RGB")
            if im.width * SIZE[1] != im.height * SIZE[0]:
                print(f"[warn] {fn} 不是 {SIZE[0]}:{SIZE[1]}，仍按目标尺寸缩，会轻微变形",
                      flush=True)
            im.resize(SIZE, Image.LANCZOS).save(os.path.join(INPUT, input_name), "PNG")
        manifest.append({
            "idx": idx,
            "source": fn,
            "name": base,
            "input": input_name,
            "output": f"{base}_land_upscaled.png",
        })
        print(f"[{idx}/{len(files)}] {base} -> {input_name} {SIZE[0]}x{SIZE[1]}", flush=True)

    json.dump(manifest, open(MANIFEST, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"manifest -> {MANIFEST}", flush=True)


if __name__ == "__main__":
    main()
