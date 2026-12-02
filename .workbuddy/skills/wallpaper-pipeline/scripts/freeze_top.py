"""背景带冻结：把顶部 N% 的画面替换成首帧，只留下方人物的 AI 微动。

Agnes 的 keyframe 模式无法稳定锁背景 —— prompt 收敛到单运动源后，
天空/远景仍会在中段被整片重画（实测顶部 0-30% 相对首帧偏离 56.7，
而合格片是 5.6~18.7）。既然模型靠不住，就直接用首帧把这一带焊死，
过渡带做羽化，避免出现横向硬边。
"""
import subprocess, sys
import numpy as np

FFMPEG = r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe"
FFPROBE = FFMPEG.replace("ffmpeg.exe", "ffprobe.exe")


def probe(path):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height,r_frame_rate,nb_frames",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    p = r.stdout.strip().split(",")
    num, den = p[2].split("/")
    return int(p[0]), int(p[1]), float(num) / float(den), int(p[3])


def run(src, dst, top=0.30, feather=0.08):
    w, h, fps, n = probe(src)
    fb = w * h * 3
    dec = subprocess.Popen([FFMPEG, "-v", "error", "-i", src, "-f", "rawvideo",
                            "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(
        [FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{w}x{h}", "-r", f"{fps:.6f}", "-i", "-",
         "-c:v", "libx264", "-crf", "18", "-preset", "medium",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst], stdin=subprocess.PIPE)

    y0 = int(h * top)
    y1 = int(h * (top + feather))
    # 羽化权重：y0 之上全用首帧(1.0)，y1 之下全用原帧(0.0)
    alpha_col = np.ones(h, dtype=np.float32)
    alpha_col[y0:y1] = 1.0 - (np.arange(y1 - y0, dtype=np.float32) / (y1 - y0))
    alpha_col[y1:] = 0.0
    alpha = alpha_col[:, None, None]

    base = None
    i = 0
    while True:
        buf = dec.stdout.read(fb)
        if len(buf) < fb:
            break
        img = np.frombuffer(buf, np.uint8).reshape(h, w, 3).astype(np.float32)
        if base is None:
            base = img.copy()
        else:
            img = img * (1 - alpha) + base * alpha
        enc.stdin.write(np.clip(img, 0, 255).astype(np.uint8).tobytes())
        i += 1
    dec.stdout.close(); dec.wait()
    enc.stdin.close(); enc.wait()
    print(f"  freeze top {top:.0%} (+{feather:.0%} feather) -> {dst} ({i} frames)", flush=True)


if __name__ == "__main__":
    top = float(sys.argv[3]) if len(sys.argv) > 3 else 0.30
    feather = float(sys.argv[4]) if len(sys.argv) > 4 else 0.08
    run(sys.argv[1], sys.argv[2], top, feather)
