"""把 I2V 视频缝成无缝循环，长度不变。

直接截断会丢时长，ping-pong 会倒放。这里把最后 N 帧替换成
    A[total-N+i] * (1-w) + A[i] * w,  w = i/(N-1)
末帧落在原第 N-1 帧上，下一帧正好是首帧，接缝差回到正常帧间差水平，
帧数、时长、fps 全部保持原样。

用法: python loop_seam.py <in.mp4> [<out.mp4>] [--n=12]
"""
import os, sys, subprocess
import numpy as np

FF = r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe"


def probe(path):
    r = subprocess.run([FF.replace("ffmpeg.exe", "ffprobe.exe"), "-v", "error",
                        "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate,nb_frames",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    w, h, fr, n = r.stdout.strip().split(",")
    num, den = fr.split("/")
    return int(w), int(h), float(num) / float(den), int(n)


def seam(src, dst, n=12):
    w, h, fps, total = probe(src)
    fs = w * h * 3

    def reader():
        p = subprocess.Popen([FF, "-v", "error", "-i", src, "-f", "rawvideo",
                              "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
        for _ in range(total):
            buf = p.stdout.read(fs)
            if len(buf) < fs:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
        p.stdout.close(); p.wait()

    head = []
    for i, f in enumerate(reader()):
        head.append(f)
        if i + 1 >= n:
            break

    enc = subprocess.Popen([FF, "-y", "-v", "error", "-f", "rawvideo",
                            "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
                            "-r", f"{fps:.6f}", "-i", "-",
                            "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                            "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst],
                           stdin=subprocess.PIPE)

    start = total - n
    for i, f in enumerate(reader()):
        if i < start:
            enc.stdin.write(f.tobytes())
            continue
        k = i - start
        wgt = k / (n - 1)
        # head 用回绕索引: k=n-1 时取 head[0]=A0，末帧正好落在首帧上，
        # 循环接缝差降到 0；否则末帧停在 A[N-1]，隔了 N-1 帧的运动量，反而更跳。
        blend = (f.astype(np.float32) * (1.0 - wgt)
                 + head[(k + 1) % n].astype(np.float32) * wgt)
        enc.stdin.write(blend.round().clip(0, 255).astype(np.uint8).tobytes())
    enc.stdin.close(); enc.wait()
    print(f"-> {dst} ({os.path.getsize(dst)/1048576:.1f}MB) {total}f 缝合 {n}f", flush=True)


if __name__ == "__main__":
    src, dst, n = None, None, 12
    for a in sys.argv[1:]:
        if a.startswith("--n="):
            n = int(a.split("=", 1)[1])
        elif src is None:
            src = a
        else:
            dst = a
    if not src:
        print(__doc__); sys.exit(1)
    if not dst:
        stem, ext = os.path.splitext(src)
        dst = stem + "_loop" + ext
    seam(src, dst, n)
