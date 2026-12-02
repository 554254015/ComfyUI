"""GrabCut 抠图：矩形初始化 + 种子点，输出带柔和羽化的 RGBA。

用法: python grabcut.py <src> <out> <x,y,w,h> [FEATHER]
"""
import sys
import numpy as np
import cv2
from PIL import Image, ImageFilter

SRC, OUT = sys.argv[1], sys.argv[2]
x, y, w, h = (int(v) for v in sys.argv[3].split(","))
FEATHER = int(sys.argv[4]) if len(sys.argv) > 4 else 6

img = cv2.imread(SRC)
H, W = img.shape[:2]
mask = np.zeros((H, W), np.uint8)
bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
rect = (x, y, w, h)
cv2.grabCut(img, mask, rect, bgd, fgd, 6, cv2.GC_INIT_WITH_RECT)

alpha = np.where((mask == 2) | (mask == 0), 0, 255).astype(np.uint8)
# 闭运算补洞，再开运算去毛刺
k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
alpha = cv2.morphologyEx(alpha, cv2.MORPH_CLOSE, k, iterations=2)
alpha = cv2.morphologyEx(alpha, cv2.MORPH_OPEN, k, iterations=1)
# 只保留最大连通块
n, lab, stats, _ = cv2.connectedComponentsWithStats(alpha, 8)
if n > 1:
    idx = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    alpha = np.where(lab == idx, 255, 0).astype(np.uint8)

a = Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(FEATHER))
rgb = Image.open(SRC).convert("RGB")
rgb.putalpha(a)
rgb.save(OUT)

prev = Image.new("RGB", rgb.size, (250, 250, 252))
prev.paste(rgb, (0, 0), rgb)
prev.save(OUT.replace(".png", "_prev.png"))
print("grabcut", rgb.size, "->", OUT)
