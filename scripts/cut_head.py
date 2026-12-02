import sys
from PIL import Image, ImageDraw, ImageFilter

SRC = sys.argv[1]
OUT = sys.argv[2]
BOX = tuple(int(v) for v in sys.argv[3].split(","))
CX, CY, RX, RY = (int(v) for v in sys.argv[4].split(","))
FEATHER = int(sys.argv[5]) if len(sys.argv) > 5 else 55

im = Image.open(SRC).convert("RGB").crop(BOX)
W, H = im.size

mask = Image.new("L", (W, H), 0)
d = ImageDraw.Draw(mask)
d.ellipse((CX - RX, CY - RY, CX + RX, CY + RY), fill=255)
mask = mask.filter(ImageFilter.GaussianBlur(FEATHER))

out = im.convert("RGBA")
out.putalpha(mask)
out.save(OUT)
print("head cut", W, H, "->", OUT)
