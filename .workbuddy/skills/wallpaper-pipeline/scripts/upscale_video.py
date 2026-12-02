"""逐帧 4x 超分视频：704x1280 -> 2816x5120 -> LANCZOS 1080x1920。

tile 拼接用 **overlap + feather mask 加权融合**（复刻 comfy.utils.tiled_scale），
不用「外扩覆盖」——覆盖式在 tile 边界会留下 1.5~2.0 的接缝比，feather 能压到 1.58。
判定基准见 ~/.workbuddy/skills/comfyui-api-upscale：黑边 pad 3.40~7.07、reflect 6.42、feather 1.58。

不走 ComfyUI 队列：Agnes 那边只是在等云端 HTTP，GPU 全程空转，
所以超分用独立进程跑，两边并行，互不排队。

tile=384 / overlap=32；FP32（FP16 在这张 Turing 卡上输出 nan）。
全链路 rgb24——ESRGAN 按 RGB 训练，别喂 BGR。

用法: python upscale_video.py <in.mp4> [...] [--model=v3|6b|x2] [--out=DIR] [--target=2560x1920] [--force]
      已存在同名产物默认跳过，--force 强制重跑；--target 缺省 1080x1920（竖版手机壁纸）
"""
import os, sys, time, subprocess
import numpy as np
import torch
from spandrel import ModelLoader

MODEL_DIR = r"D:\space\ComfyUI\models\upscale_models"
MODELS = {
    "v3": ("realesr-animevideov3.pth", 4),          # 视频默认：1.4s/帧
    "6b": ("RealESRGAN_x4plus_anime_6B.pth", 4),    # 静态图才用，10.8s/帧
    "x2": ("RealESRGAN_x2plus.pth", 2),
}
FF = r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe"
TILE, OVERLAP = 384, 32
OUT_W, OUT_H = 1080, 1920
SCALE = 4


def starts(total, tile, ov):
    """tile 起点序列，最后一块贴齐右边，避免补边。"""
    if total <= tile:
        return [0]
    step = tile - ov
    ys = list(range(0, total - tile + 1, step))
    if ys[-1] + tile < total:
        ys.append(total - tile)
    return sorted(set(ys))


def build_mask(ph, pw, feather):
    """边缘线性渐减的权重图，相邻 tile 在重叠区互补。"""
    mk = torch.ones((1, 1, ph, pw), device="cuda")
    f = max(1, min(feather, ph // 2 - 1, pw // 2 - 1))
    ramp = torch.arange(1, f + 1, device="cuda", dtype=torch.float32) / f
    mk[:, :, :f, :].mul_(ramp.view(1, 1, -1, 1))
    mk[:, :, :, :f].mul_(ramp.view(1, 1, 1, -1))
    mk[:, :, -f:, :].mul_(ramp.flip(0).view(1, 1, -1, 1))
    mk[:, :, :, -f:].mul_(ramp.flip(0).view(1, 1, 1, -1))
    return mk


def make_sr(model, scale, tile=TILE, ov=OVERLAP):
    """返回 (frame)->frame 闭包；起点、mask、权重倒数只算一次。"""
    cache = {}

    def sr(frame):
        t = (torch.from_numpy(np.ascontiguousarray(frame)).permute(2, 0, 1)
             .float().div_(255.0).unsqueeze(0).cuda())
        _, _, h, w = t.shape
        key = (h, w)
        if key not in cache:
            ys, xs = starts(h, tile, ov), starts(w, tile, ov)
            T = tile * scale
            mask = build_mask(T, T, ov * scale)
            div = torch.zeros((1, 1, h * scale, w * scale), device="cuda")
            for yy in ys:
                for xx in xs:
                    div[:, :, yy * scale:yy * scale + T, xx * scale:xx * scale + T] += mask
            cache[key] = (ys, xs, mask, div.reciprocal_())
            del div

        ys, xs, mask, inv = cache[key]
        T = tile * scale
        out = torch.zeros((1, 3, h * scale, w * scale), device="cuda")
        with torch.inference_mode():
            for yy in ys:
                for xx in xs:
                    ps = model(t[:, :, yy:yy + tile, xx:xx + tile])
                    ps.mul_(mask)
                    out[:, :, yy * scale:yy * scale + T, xx * scale:xx * scale + T] += ps
                    del ps
        out.mul_(inv).clamp_(0, 1)
        r = (out.squeeze(0).permute(1, 2, 0).mul_(255.0).round_()
             .clamp_(0, 255).byte().cpu().numpy())
        del t, out
        return r
    return sr


def resize_lanczos(mat):
    import cv2
    return cv2.resize(mat, (OUT_W, OUT_H), interpolation=cv2.INTER_LANCZOS4)


def probe(path):
    r = subprocess.run([FF.replace("ffmpeg.exe", "ffprobe.exe"), "-v", "error",
                        "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate,nb_frames",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        w, h, fr, n = r.stdout.strip().split(",")
        num, den = fr.split("/")
        return int(w), int(h), float(num) / float(den), int(n or 0)
    except Exception:
        raise RuntimeError(f"ffprobe 读不出视频规格：{path}\n{r.stdout.strip()[:200]}")


def out_name(stem):
    """竖版默认沿用 _1080.mp4；横版按实际尺寸命名，避免两种成片同名互盖。"""
    return (stem + "_1080.mp4" if (OUT_W, OUT_H) == (1080, 1920)
            else f"{stem}_{OUT_W}x{OUT_H}.mp4")


def run(src, out_dir, sr, force=False):
    w, h, fps, total = probe(src)
    stem = os.path.splitext(os.path.basename(src))[0]
    dst = os.path.join(out_dir, out_name(stem))
    if os.path.exists(dst) and not force:
        print(f"已存在，跳过: {os.path.basename(dst)}（--force 重跑）", flush=True)
        return
    # 先写 .part，跑完再改名：中途 Ctrl-C / 被杀时不会在交付/中间区留下半截 mp4，
    # 否则下次 verify 会读到没有 moov atom 的坏文件。
    part = dst + ".part.mp4"
    if w >= OUT_W:
        print(f"[warn] 源宽已是 {w}，不像 Agnes 原片（704），确认是否真要再放大", flush=True)
    print(f"{w}x{h} {fps:.2f}fps {total}f -> {OUT_W}x{OUT_H}  {stem}", flush=True)

    dec = subprocess.Popen([FF, "-v", "error", "-i", src, "-f", "rawvideo",
                            "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen([FF, "-y", "-v", "error", "-f", "rawvideo",
                            "-pix_fmt", "rgb24", "-s", f"{OUT_W}x{OUT_H}",
                            "-r", f"{fps:.6f}", "-i", "-",
                            "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                            "-pix_fmt", "yuv420p", "-movflags", "+faststart", part],
                           stdin=subprocess.PIPE)

    n = 0
    t0 = time.time()
    try:
        while True:
            buf = dec.stdout.read(w * h * 3)
            if len(buf) < w * h * 3:
                break
            mat = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            enc.stdin.write(resize_lanczos(sr(mat)).tobytes())
            n += 1
            if n % 10 == 0:
                el = time.time() - t0
                print(f"  {n}/{total}  {el/n:.1f}s/f  eta {(total-n)*el/n/60:.1f}min",
                      flush=True)
    except BaseException:
        for p in (dec, enc):
            try:
                p.kill()
            except Exception:
                pass
        if os.path.exists(part):
            os.remove(part)
        raise
    dec.stdout.close(); dec.wait()
    enc.stdin.close(); enc.wait()
    if n == 0:
        os.remove(part) if os.path.exists(part) else None
        raise RuntimeError(f"读完 0 帧，检查源文件：{src}")
    os.replace(part, dst)
    print(f"-> {dst} ({os.path.getsize(dst)/1048576:.1f}MB) {n}f "
          f"{(time.time()-t0)/60:.1f}min", flush=True)


def load_model(key):
    global SCALE
    fn, sc = MODELS[key]
    SCALE = sc
    sd = torch.load(os.path.join(MODEL_DIR, fn), map_location="cpu")
    m = ModelLoader().load_from_state_dict(sd).eval()
    print(f"model {fn} x{sc} loaded", flush=True)
    return m.model.to("cuda")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    srcs, out_dir, mkey = [], r"E:\doc\Picture\壁纸\GPTImage2\动态壁纸", "v3"
    force = "--force" in sys.argv
    for a in sys.argv[1:]:
        if a.startswith("--out="):
            out_dir = a.split("=", 1)[1]
        elif a.startswith("--target="):
            OUT_W, OUT_H = [int(x) for x in a.split("=", 1)[1].lower().split("x")]
        elif a.startswith("--model="):
            mkey = a.split("=", 1)[1]
        elif not a.startswith("--"):
            srcs.append(a)
    if mkey not in MODELS:
        print(f"未知模型 {mkey!r}，可选：{', '.join(MODELS)}"
              f"（{', '.join(v[0] for v in MODELS.values())}）")
        sys.exit(2)
    missing = [s for s in srcs if not os.path.exists(s)]
    if missing:
        print("源文件不存在：\n  " + "\n  ".join(missing))
        sys.exit(2)
    os.makedirs(out_dir, exist_ok=True)

    # 先剔除已有产物，再加载模型：否则「全都已超分」也要白等 torch/CUDA 初始化半分钟
    def dst_of(s):
        return os.path.join(out_dir, out_name(os.path.splitext(os.path.basename(s))[0]))

    pending = [s for s in srcs if force or not os.path.exists(dst_of(s))]
    for s in srcs:
        if s not in pending:
            print(f"已存在，跳过: {os.path.basename(dst_of(s))}（--force 重跑）", flush=True)
    if not pending:
        print("没有需要超分的视频")
        sys.exit(0)

    model = load_model(mkey)
    sr = make_sr(model, SCALE)
    for s in pending:
        run(s, out_dir, sr, force)
