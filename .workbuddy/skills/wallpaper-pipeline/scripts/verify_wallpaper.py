"""成片验收：规格 + 循环闭合 + 运动量 + 光照稳定性 + 背景冻结 + tile 接缝，一次跑一批。

判定（交付红线，8 秒片）：
  尺寸 1080×1920、192 帧、8.0±0.6s    —— 硬性
  首末帧差 < 1.5                        —— >2 说明 loop_seam 没生效，循环会闪
  相邻帧差 1.0~8.0                      —— <1.0 画面死板，>8.0 抖动过头
  亮度摆幅 < 1.15                       —— ≥1.35 往往就是白天变黑夜
  背景带漂移 < 25                       —— 顶部 0-30% 相对首帧的最大偏离，抓「亮度没变但内容被重画」
  接缝比 < 1.5                          —— tile 拼接露线

704×1280 的 Agnes 原片只验 帧数 + 亮度摆幅（前置闸门，别等 5 分钟超分完才发现废片）。

为什么需要「背景带漂移」这一项（2026-10-21 实测）：
  全局指标全是统计量，背景整片重绘时可以全部落在红线内 ——
  左雷那片：首末差 0.62、帧间 3.96、摆幅 1.09、接缝 1.00，四项全过，
  但顶部 0-30%（天空/月亮/塔）相对首帧偏离 38.94，全图变化量的 94% 都在这一带。
  合格片同区域：雪城 5.57、紫蝶 17.55 → 阈值定 25。

用法:
  python verify_wallpaper.py [目录|文件...] [--seconds=8] [--frames=N]
  默认扫交付目录；--seconds=4 时按 4 秒片（107 帧）判
"""
import os, sys, glob, subprocess
import numpy as np

FF = r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe"
FP = FF.replace("ffmpeg.exe", "ffprobe.exe")
DEFAULT_DIR = r"E:\doc\Picture\壁纸\GPTImage2\comfyUI生成的动态壁纸"
W, H, FPS = 1080, 1920, 24
DUR = 8.0
FRAMES = 192
TOL_FRAMES = 10          # 4 秒片实际 107 帧、8 秒片恰好 192，留点余量
TOL_DUR = 0.6
SOURCE_MAX_W = 1080      # 宽度不到 1080 当原片（704×1280、720P 变体都算）
FORCE_SOURCE = False     # --source：横版原片宽度就超 1080，只能显式指定
SRC_W, SRC_H = 704, 1280 # Agnes 原片尺寸，横版是 960×720，用 --tile-src 改


def probe(p):
    """返回 (w, h, frames, dur)；读不出就返回 None（正在写入的 mp4 没有 moov atom）。"""
    r = subprocess.run([FP, "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height,nb_frames",
                        "-show_entries", "format=duration",
                        "-of", "csv=p=0", p], capture_output=True, text=True)
    parts = [x for x in r.stdout.strip().split("\n") if x]
    try:
        w, h, n = parts[0].split(",")[:3]
        dur = [x for x in parts if x.count(".") == 1 and len(x) < 10][-1]
        return int(w), int(h), int(n), float(dur)
    except Exception:
        return None


def motion(p):
    """一次解码同时拿 循环闭合 / 帧间运动 / 亮度摆幅 / 背景带漂移。"""
    r = subprocess.run([FF, "-v", "error", "-i", p, "-vf", "scale=352:640",
                        "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                       capture_output=True)
    f = np.frombuffer(r.stdout, np.uint8).reshape(-1, 640, 352).astype(np.float32)
    if not len(f):
        return 0.0, 0.0, 1.0, 0.0, 0.0
    adj = float(np.mean([np.abs(f[i + 1] - f[i]).mean() for i in range(len(f) - 1)]))
    lum = f.mean(axis=(1, 2))
    # 顶部 30% 本该是纯背景（天空/月亮/远景），cinemagraph 要求它逐帧一致。
    # 这里取「相对首帧的最大偏离」，漂移在这里会暴露，全局亮度均值却看不出来。
    sky = f[:, :int(f.shape[1] * 0.30), :]
    bg_adj = float(np.mean([np.abs(sky[i + 1] - sky[i]).mean() for i in range(len(sky) - 1)]))
    bg_dev = float(max(np.abs(sky[i] - sky[0]).mean() for i in range(len(sky))))
    return float(np.abs(f[-1] - f[0]).mean()), adj, float(lum.max() / lum.min()), bg_adj, bg_dev


def _local_peak(arr, idx, half=6):
    """边界值 / 邻域中位数。

    不能拿全图中位数当基线：边界恰好压在发丝、建筑轮廓上时，画面本身就比中位数高 2~3 倍，
    会误判成接缝。跟前后各 6 列/行比，只有「窄峰」才是拼接造成的。
    """
    lo, hi = max(0, idx - half), min(len(arr), idx + half + 1)
    nb = np.concatenate([arr[lo:idx], arr[idx + 1:hi]])
    return arr[idx] / max(float(np.median(nb)), 1e-6)


def tile_ratio(p, w, h):
    """tile 边界接缝比：边界处梯度相对邻域的突起倍数。

    ~1.0 无缝；feather 拼接实测 1.0~1.3；外扩覆盖式 1.5~2.5；黑边 pad 3.4~7.1。
    只在成片上算（尺寸不符就是没走过本次 tile，直接返回 1.0），多取几帧取中位数。
    tile 边界按 Agnes 原片尺寸换算：原片宽 / 384 就是每个 tile 的步长。
    """
    if (w, h) != (W, H):
        return 1.0
    vals = []
    for n in (0, 48, 96, 144, 191):
        r = subprocess.run([FF, "-v", "error", "-i", p, "-vf", f"select=eq(n\\,{n})",
                            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                           capture_output=True)
        if not r.stdout:
            continue
        f = np.frombuffer(r.stdout, np.uint8).reshape(H, W).astype(np.float32)
        col = np.abs(np.diff(f, axis=1)).mean(axis=0)
        row = np.abs(np.diff(f, axis=0)).mean(axis=1)
        xb = round(384 * W / SRC_W)
        ys = [round(y * H / SRC_H) for y in (384, 768, 1152)
              if round(y * H / SRC_H) < len(row)]
        frame_vals = [_local_peak(col, xb)] + [_local_peak(row, y) for y in ys]
        vals.append(max(frame_vals))
    return float(np.median(vals)) if vals else 1.0


def check(p):
    """成片按全套红线判；宽度 <1080 的原片只验帧数 + 亮度摆幅。

    原片检查是前置闸门：超分要跑 5 分钟/条，别等超完才发现白天变黑夜。
    """
    info = probe(p)
    if info is None:
        return ["读不出规格（文件损坏或仍在写入）"], 0.0, 0.0, 1.0, 0.0, 1.0, 0.0
    w, h, n, dur = info
    source = FORCE_SOURCE or w < SOURCE_MAX_W
    seam, adj, swing, bg_adj, bg_dev = motion(p)
    tile = 1.0 if source else tile_ratio(p, w, h)
    bad = []
    if abs(n - FRAMES) > TOL_FRAMES:
        bad.append(f"帧数 {n}(应为{FRAMES})")
    # 亮度摆幅 ≥1.15 轻微漂移、≥1.35 严重（如白天变黑夜），一律拒收
    if swing >= 1.15:
        bad.append(f"亮度摆幅 {swing:.2f}x")
    # 背景带漂移 ≥25：亮度可能没变，但天空/远景被整片重画（合格片 5.6~17.6，问题片 38.9~56.7）
    if bg_dev >= 25:
        bad.append(f"背景漂移 {bg_dev:.1f}")
    if not source:
        if (w, h) != (W, H):
            bad.append(f"尺寸 {w}x{h}")
        if abs(dur - DUR) > TOL_DUR:
            bad.append(f"时长 {dur:.2f}")
        if seam >= 1.5:
            bad.append(f"首末差 {seam:.2f}")
        if not 1.0 <= adj <= 8.0:
            bad.append(f"相邻帧差 {adj:.2f}")
        # 接缝比 ≥1.5 才算可见（feather 实测 0.95~1.16，覆盖式 1.5~2.5）
        if tile >= 1.5:
            bad.append(f"接缝比 {tile:.2f}")
    return bad, seam, adj, swing, dur, tile, bg_dev


if __name__ == "__main__":
    args = []
    for a in sys.argv[1:]:
        if a.startswith("--seconds="):
            DUR = float(a.split("=", 1)[1])
            FRAMES = round(DUR * FPS)
        elif a.startswith("--frames="):
            FRAMES = int(a.split("=", 1)[1])
        elif a.startswith("--size="):
            # 源图不是 9:16 时（如 1:2 双联图拆分），成片是 1080×2160，按实际比例判
            W, H = [int(x) for x in a.split("=", 1)[1].lower().split("x")]
        elif a == "--source":
            FORCE_SOURCE = True
        elif a.startswith("--tile-src="):
            SRC_W, SRC_H = [int(x) for x in a.split("=", 1)[1].lower().split("x")]
        else:
            args.append(a)
    args = args or [DEFAULT_DIR]

    files = []
    for a in args:
        files += sorted(glob.glob(os.path.join(a, "*.mp4"))) if os.path.isdir(a) else [a]
    if not files:
        print(f"没有找到 mp4：{args}")
        sys.exit(2)

    print(f"判据：{FRAMES}±{TOL_FRAMES} 帧 / {DUR:.1f}±{TOL_DUR}s / "
          f"{W}×{H}（宽<{SOURCE_MAX_W} 按原片只验帧数+摆幅）\n")
    print(f"{'文件':<40}{'首末差':>7}{'帧间':>6}{'摆幅':>6}{'背景漂':>7}{'接缝':>6}{'时长':>8}  判定")
    fails = 0
    for p in files:
        if not os.path.exists(p):
            print(f"{os.path.basename(p):<40}  MISSING")
            fails += 1
            continue
        bad, seam, adj, swing, dur, tile, bg_dev = check(p)
        tag = "PASS" if not bad else "FAIL " + ", ".join(bad)
        print(f"{os.path.basename(p):<40}{seam:>7.2f}{adj:>6.2f}{swing:>6.2f}"
              f"{bg_dev:>7.1f}{tile:>6.2f}{dur:>8.3f}  {tag}")
        fails += bool(bad)
    print(f"\n{len(files)} 个，通过 {len(files) - fails}，失败 {fails}")
    sys.exit(1 if fails else 0)
