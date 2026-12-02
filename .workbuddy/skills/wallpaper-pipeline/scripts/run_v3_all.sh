#!/usr/bin/env bash
#!/usr/bin/env bash
# 7 条壁纸全流程收尾：v3 视频超分 -> 循环缝合。
# 中间产物(704 原片、未缝合的 _1080)落 output/wallpaper 草稿区，只有缝合后的成品进交付目录。
# 动态壁纸\ 是用户人工检查后的自留区，管线不写。
# 从任何目录调用都可以：所有路径按脚本自身位置解析。
#
# 起于 1021：文件名不再写死。扫 $MID/*_wallpaper.mp4（排除已超分的 _1080），
# 换批次 / 加图都不用改脚本。已有产物默认跳过，FORCE=1 强制重跑。
set -u
SK="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MID="D:/space/ComfyUI/output/wallpaper"
OUT="E:/doc/Picture/壁纸/GPTImage2/comfyUI生成的动态壁纸"
PY="E:/dev/anaconda3/python.exe"
FORCE_FLAG=""
[ "${FORCE:-0}" = "1" ] && FORCE_FLAG="--force"

shopt -s nullglob
FP="D:/dev/ffmpeg-5.0-essentials_build/bin/ffprobe.exe"
SRCS=()
for f in "$MID"/*_wallpaper.mp4; do
  case "$f" in *_wallpaper_1080.mp4) continue;; esac
  # 只认 Agnes 原片（宽 704）。这个目录里混着历史批次的 *_wallpaper.mp4（1080/4K 都有），
  # 光靠文件名通配会把老片再超分一遍，还会被 loop_seam 塞进交付目录。
  wp=$("$FP" -v error -select_streams v:0 -show_entries stream=width -of csv=p=0 "$f" 2>/dev/null)
  [ "${wp:-0}" = "704" ] && SRCS+=("$f")
done
if [ ${#SRCS[@]} -eq 0 ]; then
  echo "没有找到 704×1280 的 Agnes 原片（$MID/*_wallpaper.mp4），先跑第 2 步生成"
  exit 1
fi
echo "=== upscale (v3)：${#SRCS[@]} 条 ==="
"$PY" "$SK/upscale_video.py" --model=v3 --out="$MID" $FORCE_FLAG "${SRCS[@]}"

echo "=== loop seam ==="
for src in "${SRCS[@]}"; do
  base="$(basename "$src" _wallpaper.mp4)"
  mid="$MID/${base}_wallpaper_1080.mp4"
  [ -f "$mid" ] || { echo "MISSING $mid"; continue; }
  dst="$OUT/${base}_wallpaper_1080x1920.mp4"
  [ -f "$dst" ] && [ -z "$FORCE_FLAG" ] && { echo "跳过（已交付）: $(basename "$dst")"; continue; }
  "$PY" "$SK/loop_seam.py" "$mid" "$dst" --n=12 \
    2>&1 | grep -v "Error\|av_interleaved"
done
echo "ALL FINISHED"
