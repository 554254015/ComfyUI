"""多椭圆抠图：头 + 毛领 + 肩膀，合成柔和遮罩。

用法: python cut_head2.py <src> <out> <BOX> "<cx,cy,rx,ry;cx,cy,rx,ry;...>" [FEATHER]
"""
import sys
from PIL import Image, ImageDraw, ImageFilter

SRC, OUT = sys.argv[1], sys.argv[2]
BOX = tuple(int(v) for v in sys.argv[3].split(","))
ELLS = [tuple(int(v) for v in e.split(",")) for e in sys.argv[4].split(";")]
FEATHER = int(sys.argv[5]) if len(sys.argv) > 5 else 32

im = Image.open(SRC).convert("RGB").crop(BOX)
W, H = im.size

mask = Image.new("L", (W, H), 0)
d = ImageDraw.Draw(mask)
for cx, cy, rx, ry in ELLS:
    d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=255)
mask = mask.filter(ImageFilter.GaussianBlur(FEATHER))

out = im.convert("RGBA")
out.putalpha(mask)
out.save(OUT)
print("cut", W, H, "->", OUT)
