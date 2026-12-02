"""抽帧拼图做 ROI 目视质检：全帧 / 脸部 / 手部道具 三行对比。

成片名含中文，先复制成 ASCII 名再交给 ffmpeg，规避中文路径参数问题。
"""
import os
import shutil
import subprocess

from PIL import Image

FFDIR = r"D:\dev\ffmpeg-5.0-essentials_build\bin"
FFMPEG = os.path.join(FFDIR, "ffmpeg.exe")
FFPROBE = os.path.join(FFDIR, "ffprobe.exe")
WALL = r"D:\space\ComfyUI\output\wallpaper"
TMP = r"D:\space\ComfyUI\output\_roi_tmp"
TILE_W = 352
TIMES = [1.0, 3.0, 5.0, 7.0]

os.makedirs(TMP, exist_ok=True)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        print("  FFMPEG ERR:", r.stderr.decode("utf-8", "ignore")[-300:])
    return r.returncode == 0


def hstack(imgs):
    canvas = Image.new("RGB", (TILE_W * len(imgs), imgs[0].height), (255, 255, 255))
    for i, im in enumerate(imgs):
        canvas.paste(im, (i * TILE_W, 0))
    return canvas


def fit(im, w):
    return im.resize((w, max(1, int(im.height * w / im.width))), Image.LANCZOS)


videos = sorted(
    f for f in os.listdir(WALL)
    if f.endswith(".mp4") and ("9月29日" in f or "9月30日" in f)
)
print("目标成片:", videos)

for vi, v in enumerate(videos):
    src = os.path.join(WALL, v)
    local = os.path.join(TMP, f"src{vi}.mp4")
    shutil.copy2(src, local)

    info = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,nb_frames,r_frame_rate",
         "-of", "csv=p=0", local],
        capture_output=True, text=True,
    ).stdout.strip()
    parts = info.split(",")
    W, H = int(parts[0]), int(parts[1])
    print(f"--- [{vi}] {v}")
    print(f"    规格 w={W} h={H} frames={parts[2]} fps={parts[3]}")

    frames = []
    for ti, t in enumerate(TIMES):
        out = os.path.join(TMP, f"f{vi}_{ti}.png")
        run([FFMPEG, "-y", "-loglevel", "error", "-ss", str(t), "-i", local,
             "-frames:v", "1", out])
        frames.append(Image.open(out).convert("RGB"))

    fx0, fx1 = int(W * 0.30), int(W * 0.78)
    fy0, fy1 = int(H * 0.10), int(H * 0.40)
    hy0, hy1 = int(H * 0.45), int(H * 0.95)

    row_full = hstack([fit(im, TILE_W) for im in frames])
    row_face = hstack([fit(im.crop((fx0, fy0, fx1, fy1)), TILE_W) for im in frames])
    row_hand = hstack([fit(im.crop((0, hy0, W, hy1)), TILE_W) for im in frames])

    total_h = row_full.height + row_face.height + row_hand.height
    canvas = Image.new("RGB", (TILE_W * len(frames), total_h), (255, 255, 255))
    y = 0
    for row in (row_full, row_face, row_hand):
        canvas.paste(row, (0, y))
        y += row.height

    dst = os.path.join(TMP, f"roi_{vi}.png")
    canvas.save(dst)
    print(f"    拼图 -> {dst}  {canvas.size}  (行:全帧 {row_full.height} / 脸 {row_face.height} / 手 {row_hand.height})")
