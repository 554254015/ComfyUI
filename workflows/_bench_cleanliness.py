#!/usr/bin/env python
"""量化「脏」：对比不同来源出图的对比度、饱和度、暗部与高频能量。

GPT Image 2 的「脏」肉眼表现为灰雾 + 涂抹，落到指标上就是：
对比度低、暗部不黑、色彩发灰。统一缩到短边 768 再算，避免分辨率差异干扰。

用法：
    python workflows/_bench_cleanliness.py img1.png img2.png ...
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image

SHORT = 768


def load(path):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    scale = SHORT / min(w, h)
    size = (round(w * scale), round(h * scale))
    return np.asarray(im.resize(size, Image.LANCZOS), dtype=np.float32) / 255.0


def metrics(a):
    lum = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    mx, mn = a.max(axis=2), a.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0).mean()

    # 3x3 均值模糊后的偏离量：噪声和锐利线条都会抬高它，需配合对比度一起看
    pad = np.pad(lum, 1, mode="edge")
    blur = sum(pad[i:i + lum.shape[0], j:j + lum.shape[1]]
               for i in range(3) for j in range(3)) / 9
    return {
        "亮度均值": lum.mean(),
        "对比度": lum.std(),
        "饱和度": sat,
        "暗部P1": np.percentile(lum, 1),
        "亮部P99": np.percentile(lum, 99),
        "高频": np.abs(lum - blur).std(),
    }


def main():
    if len(sys.argv) < 2:
        raise SystemExit("用法：python workflows/_bench_cleanliness.py img1.png img2.png ...")
    print(f"{'图':<26}{'亮度均值':>9}{'对比度':>9}{'饱和度':>9}{'暗部P1':>9}{'亮部P99':>9}{'高频':>9}")
    for path in sys.argv[1:]:
        m = metrics(load(path))
        name = Path(path).stem[:24]
        print(f"{name:<26}" + "".join(f"{v:>9.4f}" for v in m.values()))


if __name__ == "__main__":
    main()
