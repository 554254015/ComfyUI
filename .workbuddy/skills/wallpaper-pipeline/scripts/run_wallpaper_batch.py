"""批量生成 8 秒动态壁纸：读 prompts.json，串行调 Agnes（复用 gen 的提交与重试逻辑）。

输入图用超分后的 wall1080_XX.png，保证喂给模型的是锐利首帧。

**按文件名对图，不按序号**：先读超分目录的 manifest.json，用 prompts.json 里的
name 去找同名源图对应的 wall1080 文件。序号只在 manifest 缺位时兜底。
（起于 1021：之前靠 sorted 顺序恰好等于 idx，加一张图就会让 prompt 配到别人脸上，
而且不报错——只会产出一条运动元素和画面完全不搭的片子。）

用法: python run_wallpaper_batch.py [--only=1,3] [--seconds=8] [--force]
      横版管线: --prompts=prompts_landscape.json --manifest=... --mid=DIR --aspect=4:3
"""
import os, sys, json, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_wallpaper_motion import run, wait_server, MID_OUT

HERE = os.path.dirname(os.path.abspath(__file__))
PROMPTS = os.path.join(HERE, "prompts.json")
MANIFEST = r"E:\doc\Picture\壁纸\GPTImage2\重绘超分后的图片\manifest.json"

TEMPLATE = """以这张图片作为唯一基准，生成一段 8 秒无缝循环的手机壁纸动画（cinemagraph）。

镜头完全锁定：机位、焦距、构图与画面裁切自始至终不变，没有推拉摇移，没有任何缩放。

人物完全冻结：她的位置、大小、轮廓、身体姿态、手臂与手的位置和角度、脸部朝向、五官、眼睛形状与视线方向、表情、发型走势、服装结构与褶皱，每一帧都必须与这张图片完全一致。她不转头、不起身、不改变姿态。

曝光、白平衡、色温与整体色调全程恒定，不出现亮度起伏、闪烁或色偏。

唯一允许运动的元素只有：{motion}

{extra}

首帧与末帧完全一致，循环衔接处无缝，整段像一张会呼吸的照片。"""


def load_manifest(path=MANIFEST):
    """name -> wall1080 文件名"""
    if not os.path.exists(path):
        print(f"[warn] 没有 manifest：{path}\n"
              f"       退回按 idx 拼图名，加图/改名后可能错位。先跑 upscale_wallpapers.py。",
              flush=True)
        return {}
    data = json.load(open(path, encoding="utf-8"))
    return {d["name"]: d["input"] for d in data}


def resolve_image(it, by_name):
    if it["name"] in by_name:
        return by_name[it["name"]], "manifest"
    return f"wall1080_{it['idx']:02d}.png", "idx-fallback"


def main():
    only, seconds, force = None, 8, "--force" in sys.argv
    dry = "--dry-run" in sys.argv
    prompts, manifest, mid, aspect = PROMPTS, MANIFEST, MID_OUT, None
    for a in sys.argv[1:]:
        if a.startswith("--only="):
            only = {int(v) for v in a.split("=", 1)[1].split(",")}
        elif a.startswith("--seconds="):
            seconds = int(a.split("=", 1)[1])
        elif a.startswith("--prompts="):
            prompts = a.split("=", 1)[1]
        elif a.startswith("--manifest="):
            manifest = a.split("=", 1)[1]
        elif a.startswith("--mid="):
            mid = a.split("=", 1)[1]
        elif a.startswith("--aspect="):
            aspect = a.split("=", 1)[1]
    if not 4 <= seconds <= 12:
        print(f"seconds 只支持 4~12（Agnes 限制），当前 {seconds}")
        sys.exit(2)

    items = json.load(open(prompts, encoding="utf-8"))
    if only:
        items = [i for i in items if i["idx"] in only]
    by_name = load_manifest(manifest)

    # 开跑前先把「哪条 prompt 配哪张图」打印出来，错位一眼能看见
    plan = [(it, *resolve_image(it, by_name)) for it in items]
    print(f"{'idx':>3}  {'图':<18}{'名称':<26}来源", flush=True)
    for it, img, src in plan:
        flag = "" if src == "manifest" else "  <-- 注意"
        exists = os.path.exists(os.path.join(mid, it["name"] + "_wallpaper.mp4"))
        state = "已有" if exists else "将生成"
        print(f"{it['idx']:>3}  {img:<18}{it['name']:<26}{src:<14}{state}{flag}",
              flush=True)

    if dry:
        print("\n--dry-run：只核对对应关系，不调 Agnes")
        return

    wait_server()
    ok, fail, skip = [], [], []
    for it, img, _src in plan:
        tag = it["name"] + "_wallpaper"
        if os.path.exists(os.path.join(mid, tag + ".mp4")) and not force:
            print(f"\n=== [{it['idx']}] {it['name']}  已存在，跳过（--force 重跑）",
                  flush=True)
            skip.append(tag)
            continue
        prompt = it.get("prompt") or TEMPLATE.format(motion=it["motion"], extra=it["extra"])
        print(f"\n=== [{it['idx']}] {it['name']}  prompt={len(prompt)}chars ===",
              flush=True)
        # Agnes 会偶发 503(队列满)/429(限流)，单条失败不该拖垮整批
        for attempt in range(1, 7):
            try:
                run(img, prompt, not it.get("no_last"), seconds, 0, mid, tag, aspect)
                ok.append(tag)
                break
            except Exception as e:
                msg = str(e)
                if ("503" not in msg and "429" not in msg) or attempt == 6:
                    print(f"  FAILED: {msg[:300]}", flush=True)
                    fail.append((tag, msg[:200]))
                    break
                print(f"  [busy] retry {attempt}/5 in 60s", flush=True)
                time.sleep(60)

    print(f"\nbatch done: ok={len(ok)} fail={len(fail)} skip={len(skip)}")
    for t, e in fail:
        print("  FAIL", t, e)


if __name__ == "__main__":
    main()
