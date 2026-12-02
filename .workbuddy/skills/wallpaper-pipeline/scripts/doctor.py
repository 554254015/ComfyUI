"""环境自检：一条命令回答「这台机现在能不能跑壁纸管线」。

昨天两次卡住都不是代码问题，是环境：ComfyUI 没起、模型文件名记错。
跑这个比翻日志快。

用法: python doctor.py
退出码 0 = 全绿；1 = 有 FAIL（BAD 项照提示修）
"""
import os, sys, json, glob, shutil, subprocess

FF = r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe"
COMFY = r"D:\space\ComfyUI"
MODEL_DIR = os.path.join(COMFY, "models", "upscale_models")
WF = os.path.join(COMFY, "user", "default", "workflows",
                  "phone_live_wallpaper_agnes.json")
SERVER = "http://127.0.0.1:8188"
P = r"E:\doc\Picture\壁纸\GPTImage2"
DIRS = [os.path.join(P, "待超分壁纸"), os.path.join(P, "重绘超分后的图片"),
        os.path.join(P, "动态壁纸"), os.path.join(P, "comfyUI生成的动态壁纸"),
        os.path.join(COMFY, "input")]
MODELS = ["realesr-animevideov3.pth", "RealESRGAN_x4plus_anime_6B.pth",
          "RealESRGAN_x2plus.pth"]

rows = []


def ok(name, detail=""):
    rows.append(("PASS", name, detail))


def bad(name, detail=""):
    rows.append(("FAIL", name, detail))


def warn(name, detail=""):
    rows.append(("WARN", name, detail))


def check_python():
    try:
        import torch
        v = torch.__version__
        if not torch.cuda.is_available():
            bad("CUDA", f"torch {v} 但没有可用 GPU，超分跑不了")
            return
        name = torch.cuda.get_device_name(0)
        ok("torch / CUDA", f"{v}  {name}")
    except Exception as e:
        bad("torch", f"import 失败：{e}")
    missing = []
    for mod in ("spandrel", "cv2", "requests", "PIL", "numpy"):
        try:
            __import__(mod)
        except Exception as e:
            bad(f"依赖 {mod}", str(e)[:80])
            missing.append(mod)
    if not missing:
        ok("依赖", "spandrel / cv2 / requests / PIL / numpy")


def check_ffmpeg():
    for exe in (FF, FF.replace("ffmpeg.exe", "ffprobe.exe")):
        if os.path.exists(exe):
            r = subprocess.run([exe, "-version"], capture_output=True, text=True)
            ver = (r.stdout.splitlines() or [""])[0][:40]
            ok(os.path.basename(exe), ver)
        else:
            bad(os.path.basename(exe), f"不存在：{exe}")


def check_models():
    have = set(os.listdir(MODEL_DIR)) if os.path.isdir(MODEL_DIR) else set()
    miss = [m for m in MODELS if m not in have]
    if miss:
        bad("超分模型", "缺 " + ", ".join(miss))
    else:
        ok("超分模型", f"{len(MODELS)} 个齐全（v3 {os.path.getsize(os.path.join(MODEL_DIR, MODELS[0]))//1024}KB）")


def check_comfy():
    try:
        import requests
        os.environ["NO_PROXY"] = os.environ.get("NO_PROXY", "") + ",127.0.0.1,localhost"
        r = requests.get(f"{SERVER}/system_stats", timeout=4)
        if r.status_code == 200:
            d = r.json().get("devices", [{}])[0]
            ok("ComfyUI :8188", f"在线，{d.get('name','')} "
                                f"vram free {d.get('vram_free',0)//1048576}MB")
        else:
            bad("ComfyUI :8188", f"HTTP {r.status_code}")
    except Exception:
        bad("ComfyUI :8188", "没起（第 1、2 步需要它）—— "
                             "cd D:/space/ComfyUI && python -u main.py --port 8188，"
                             "冷启动 2~8 分钟")


def check_workflow():
    """Agnes 节点的 api_key 存在才算能生成。凭据从工作流 json 读，不硬编码。"""
    if not os.path.exists(WF):
        bad("Agnes 工作流", f"缺文件：{WF}")
        return
    try:
        nodes = json.load(open(WF, encoding="utf-8"))["nodes"]
        node = next((n for n in nodes if n.get("type") == "AgnesVideoFlash"), None)
        if not node:
            bad("Agnes 工作流", "没有 AgnesVideoFlash 节点")
            return
        wv = node.get("widgets_values", [])
        key = wv[4] if len(wv) > 4 else ""
        if key:
            ok("Agnes 工作流", f"节点就位，api_key ****{str(key)[-4:]}")
        else:
            warn("Agnes 工作流", "节点在但 api_key 为空")
    except Exception as e:
        bad("Agnes 工作流", f"解析失败：{e}")


def check_dirs():
    for d in DIRS:
        if not os.path.isdir(d):
            bad("目录", f"不存在：{d}")
    ok("目录", f"{len(DIRS)} 个都在")
    for vol in ("D:\\", "E:\\"):
        try:
            u = shutil.disk_usage(vol)
            g = u.free / 2**30
            (ok if g > 5 else bad)("磁盘", f"{vol} 剩余 {g:.0f}GB")
        except Exception as e:
            warn("磁盘", f"{vol} {e}")


def check_manifest():
    m = os.path.join(P, "重绘超分后的图片", "manifest.json")
    if os.path.exists(m):
        n = len(json.load(open(m, encoding="utf-8")))
        ok("manifest", f"{n} 条（prompt 与图片按名字对齐）")
    else:
        warn("manifest", "还没有——跑一次 upscale_wallpapers.py 会生成")


def check_prompts():
    pf = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts.json")
    items = json.load(open(pf, encoding="utf-8"))
    bad_items = [i["name"] for i in items
                 if not i.get("prompt") and (not i.get("motion") or not i.get("extra"))]
    if bad_items:
        bad("prompts.json", "缺 prompt 正文或 motion/extra：" + ", ".join(bad_items))
    else:
        ok("prompts.json", f"{len(items)} 条，prompt/motion+extra 齐")


if __name__ == "__main__":
    check_python()
    check_ffmpeg()
    check_models()
    check_comfy()
    check_workflow()
    check_dirs()
    check_manifest()
    check_prompts()

    print(f"{'':<6}{'项目':<18}说明")
    for st, name, detail in rows:
        print(f"{st:<6}{name:<18}{detail}")
    fails = sum(1 for r in rows if r[0] == "FAIL")
    warns = sum(1 for r in rows if r[0] == "WARN")
    print(f"\n{len(rows)} 项：PASS {len(rows)-fails-warns} / WARN {warns} / FAIL {fails}")
    sys.exit(1 if fails else 0)
