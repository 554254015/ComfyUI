"""背景漂移检测：把「应该完全静止」的区域单独拎出来算运动量。

全局指标（亮度摆幅 / 全图帧间差）会被人物微动和特效淹没，
背景整片重绘时亮度均值可能一点没变（左图月亮消失、塔移位，摆幅仍只有 1.09x）。
这里按画面比例切 3 个带，分别算「相邻帧差」和「相对首帧的最大偏离」。
"""
import subprocess, sys, glob, os
import numpy as np

FF = r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe"
BANDS = [("顶部 0-30%", 0.00, 0.30), ("顶部 0-45%", 0.00, 0.45), ("全图", 0.00, 1.00)]


def frames(p):
    import json
    pr = subprocess.run([FF.replace("ffmpeg.exe", "ffprobe.exe"), "-v", "error",
                         "-select_streams", "v:0", "-show_entries", "stream=width,height",
                         "-of", "csv=p=0", p], capture_output=True, text=True)
    W, H = [int(x) for x in pr.stdout.strip().split(",")[:2]]
    tw = 352
    th = round(H * tw / W / 2) * 2
    r = subprocess.run([FF, "-v", "error", "-i", p, "-vf", f"scale={tw}:{th}",
                        "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, th, tw).astype(np.float32)


def report(p):
    f = frames(p)
    if not len(f):
        print(f"{p}: 读不出来")
        return
    n, h, w = f.shape
    print(f"\n{os.path.basename(p)}  {n} 帧 {w}x{h}(降采样)")
    print(f"  {'区域':<14}{'相邻帧差':>10}{'离首帧峰值':>12}{'末帧离首帧':>12}")
    for name, a, b in BANDS:
        seg = f[:, int(a * h):int(b * h), :]
        adj = float(np.mean([np.abs(seg[i + 1] - seg[i]).mean() for i in range(n - 1)]))
        dev = float(np.mean([np.abs(seg[i] - seg[0]).mean() for i in range(n)]).max())
        dev = float(max(np.abs(seg[i] - seg[0]).mean() for i in range(n)))
        tail = float(np.abs(seg[-1] - seg[0]).mean())
        print(f"  {name:<14}{adj:>10.2f}{dev:>12.2f}{tail:>12.2f}")


if __name__ == "__main__":
    args = sys.argv[1:] or [r"E:\下载\split\final"]
    files = []
    for a in args:
        files += sorted(glob.glob(os.path.join(a, "*.mp4"))) if os.path.isdir(a) else [a]
    for p in files:
        report(p)
