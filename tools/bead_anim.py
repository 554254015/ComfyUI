"""给动态壁纸里的水珠加独立浮动动画（程序化，不重绘）。

为什么不用 I2V 模型: Agnes 在 720P 下对水珠这种小元素一动就重绘，
实测把水珠整片擦成平滑海面（见 ganyu_water_v1 的 2s 后帧）。
所以改成对水珠局部做平滑位移场 warp —— 人物和背景一个像素都不动。

原理:
    每颗水珠在半径 R=r*reach 的圆内整体平移，位移量按正弦随时间变化，
    圆外用 smoothstep 衰减到 0。背景本身是海面，局部平移看不出接缝，
    视觉上就是水珠在缓缓上浮。

循环: 频率取整数周期（cycles/时长），首末帧位移相同，天然无缝。

用法:
    python bead_anim.py <in.mp4> <out.mp4> --beads="cx,cy,r;cx,cy,r;..."
"""
import os, sys, math, subprocess
import numpy as np
import cv2

FF = r"D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe"


def parse_beads(s):
    out = []
    for part in s.split(";"):
        part = part.strip()
        if not part:
            continue
        cx, cy, r = [float(v) for v in part.split(",")]
        out.append((cx, cy, r))
    return out


def build_field(w, h, beads, t, dur, amp_scale, reach):
    """返回 map_x, map_y（remap 用）。只算水珠附近，其余恒等。"""
    mx = np.tile(np.arange(w, dtype=np.float32), (h, 1))
    my = np.tile(np.arange(h, dtype=np.float32)[:, None], (1, w))
    if not beads:
        return mx, my

    off = np.zeros((h, w), np.float32)
    offx = np.zeros((h, w), np.float32)
    for i, (cx, cy, r) in enumerate(beads):
        # 整数周期保证循环闭合；不同水珠给不同相位/周期，避免整齐划一
        cycles = 1 + (i % 2)                      # 1 或 2 个完整周期
        phase = i * 1.7
        amp = r * amp_scale
        dy = amp * math.sin(2 * math.pi * cycles * t / dur + phase)
        dx = amp * 0.35 * math.cos(2 * math.pi * cycles * t / dur + phase)

        R = r * reach
        x0, x1 = int(max(0, cx - R - 4)), int(min(w, cx + R + 4))
        y0, y1 = int(max(0, cy - R - 4)), int(min(h, cy + R + 4))
        if x1 <= x0 or y1 <= y0:
            continue
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / R
        wgt = np.clip(1.0 - d, 0.0, 1.0)
        wgt = wgt * wgt * (3.0 - 2.0 * wgt)       # smoothstep，边界无痕
        off[y0:y1, x0:x1] += wgt * dy
        offx[y0:y1, x0:x1] += wgt * dx

    return mx + offx, my + off


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    bead_arg = ""
    amp_scale, reach = 0.75, 2.4
    for a in sys.argv[3:]:
        if a.startswith("--beads="):
            bead_arg = a.split("=", 1)[1]
        elif a.startswith("--amp="):
            amp_scale = float(a.split("=", 1)[1])
        elif a.startswith("--reach="):
            reach = float(a.split("=", 1)[1])

    beads = parse_beads(bead_arg)
    cap = cv2.VideoCapture(src)
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    dur = total / fps
    print(f"{W}x{H} {fps:.2f}fps {total}f {dur:.2f}s  beads={len(beads)}", flush=True)

    p_out = subprocess.Popen(
        [FF, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
         "-s", f"{W}x{H}", "-r", f"{fps:.6f}", "-i", "-",
         "-c:v", "libx264", "-crf", "16", "-preset", "medium",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst],
        stdin=subprocess.PIPE)

    # 位移场只依赖时间，逐帧构建（beads 数量少，开销可忽略）
    i = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        mx, my = build_field(W, H, beads, i / fps, dur, amp_scale, reach)
        out = cv2.remap(frame, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        p_out.stdin.write(out.tobytes())
        i += 1
        if i % 24 == 0:
            print(f"  {i}/{total}", flush=True)
    cap.release()
    p_out.stdin.close(); p_out.wait()
    print(f"-> {dst} ({os.path.getsize(dst)/1024/1024:.1f}MB) {i} frames")
