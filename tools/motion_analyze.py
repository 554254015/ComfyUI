"""量化视频各区域的帧间运动能量，用来看「哪些地方在动」。

思路: 每帧降采样成灰度 -> 相邻帧 abs diff -> 按区域累加取均值。
水珠/浪花这类细节运动在低分辨率下会衰减，所以默认按 270x480 计算，
既可比较区域间的相对强弱，也可比较同一区域在不同版本间的绝对变化。

用法:
    python motion_analyze.py <video.mp4> [<video2.mp4> ...]
"""
import subprocess, sys
import numpy as np

FF = r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe"
W, H = 270, 480

# (名称, y0, y1, x0, x1) —— 坐标按 1080x1920 竖屏给出
REGIONS = [
    ("天空",        0,   700,    0, 1080),
    ("人物躯干",    900, 1400,  300,  800),
    ("水珠带-左",   950, 1300,   60,  280),
    ("水珠带-右",   950, 1300,  800, 1020),
    ("脚下浪花",   1500, 1920,    0, 1080),
    ("全景",        0,   1920,    0, 1080),
]


def analyze(path):
    p = subprocess.Popen(
        [FF, "-v", "error", "-i", path, "-vf", f"scale={W}:{H}",
         "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE)
    fb = W * H
    prev, acc, n = None, np.zeros((H, W), np.float32), 0
    while True:
        buf = p.stdout.read(fb)
        if len(buf) < fb:
            break
        f = np.frombuffer(buf, np.uint8).reshape(H, W).astype(np.float32)
        if prev is not None:
            acc += np.abs(f - prev)
            n += 1
        prev = f
    p.stdout.close(); p.wait()
    return acc / max(n, 1), n + 1


def crop(acc, y0, y1, x0, x1):
    return acc[int(H * y0 / 1920):int(H * y1 / 1920),
               int(W * x0 / 1080):int(W * x1 / 1080)]


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    results = {}
    for v in sys.argv[1:]:
        acc, nf = analyze(v)
        results[v] = {name: float(crop(acc, *r).mean()) for name, *r in REGIONS}
        print(f"{v}\n  {nf} frames")
        for name, val in results[v].items():
            print(f"    {name:<10} {val:6.2f}  {'#' * int(val * 25)}")
        print()

    if len(results) > 1:
        keys = list(results)
        print("对比 (倍数 = 后片 / 前片):")
        for name, *_ in REGIONS:
            a, b = results[keys[0]][name], results[keys[-1]][name]
            print(f"    {name:<10} {a:6.2f} -> {b:6.2f}   x{b / max(a, 1e-6):.2f}")
