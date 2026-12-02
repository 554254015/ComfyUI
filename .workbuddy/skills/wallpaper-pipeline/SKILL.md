---
name: wallpaper-pipeline
description: 本机手机动态壁纸全流程——静态图超分 → Agnes 8 秒 I2V → 视频逐帧超分到 1080×1920 → 循环缝合 → 交付。当用户要求「做动态壁纸」「把这几张图做成视频」「超分这批壁纸」，或提到 待超分壁纸 / 重绘超分后的图片 / comfyUI生成的动态壁纸 这些目录时使用。
agent_created: true
---

# 手机动态壁纸管线（D:\space\ComfyUI 专用）

**脚本随 skill 自带**在 `scripts/`，与本文档同一套、同版本，不用去 `tools/` 找，也不要另写。
细节与踩坑全量记录在 `D:\space\ComfyUI\CLAUDE.md`（坑 14~22 就是本管线校准出来的）。

```bash
SK="D:/space/ComfyUI/.workbuddy/skills/wallpaper-pipeline/scripts"
PY="E:/dev/anaconda3/python.exe"      # 有 torch + spandrel + cv2
P="E:/doc/Picture/壁纸/GPTImage2"
WK="D:/space/ComfyUI/output/wallpaper"   # 中间产物草稿区（704 原片 / 未缝合 _1080），缝合交付后即删
```

| 脚本 | 作用 |
|---|---|
| `doctor.py` | **开跑前自检**：CUDA / 依赖 / ffmpeg / 三个模型 / ComfyUI 在线 / Agnes 凭据 / 目录 / 磁盘 / manifest |
| `image_tone_fix.py` | 源图「洗脏」（压黑位 / 补饱和），`--luma-only --black 0.15` 为温和档 |
| `bench_cleanliness.py` | 量化脏不脏：亮度均值 / 对比度 / 饱和度 / 暗部 P1 / 高频，洗脏前后对比用 |
| `upscale_wallpapers.py` | 静态图超分（走 ComfyUI API），写 `manifest.json`，已有产物默认跳过 |
| `gen_wallpaper_motion.py` | 单条 Agnes 生成；被批量脚本 import，别直接调 `run()` |
| `run_wallpaper_batch.py` | 批量生成 + 503/429 重试；`--dry-run` 只核对 prompt↔图 的对应关系 |
| `prompts.json` | 每条片的运动 prompt（按画面元素定制） |
| `prompts_landscape.json` | 横版两条的 prompt，**写完整正文**（不套竖版模板，模板里「发型走势每帧一致」会把发丝冻死） |
| `landscape_prep.py` | 横版首帧准备：`*_4x.png` → `input/land_XX.png`（1920×1440，4:3）+ `manifest_landscape.json` |
| `upscale_video.py` | 视频逐帧超分，`--model=v3\|6b\|x2`，已有产物默认跳过，`--force` 重跑 |
| `loop_seam.py` | 循环缝合（回绕索引） |
| `verify_wallpaper.py` | 验收：规格 / 首末差 / 帧间差 / 亮度摆幅 / **背景漂移** / 接缝比，`--seconds=4\|8` `--size=WxH` 换判据 |
| `bg_drift.py` | 分带诊断：顶部 0-30% / 0-45% / 全图 各自的帧差与离首帧峰值，定位「背景还是人物在动」 |
| `freeze_top.py` | 把顶部 N% 焊成首帧（带羽化）。**最后手段**：人物头部/发丝伸进冻结带时会出现「上半静止下半在动」，只有顶部是纯天空时可用 |
| `run_v3_all.sh` | 已有 704 原片时的超分+缝合一把梭（自动只挑 704 宽的 Original，`FORCE=1` 重跑） |

所有脚本用绝对路径内部定位，**从任何工作目录调用都可以**。

**prompt 和图片靠 `manifest.json` 按名字对齐**，不靠序号：`upscale_wallpapers.py` 产出
`重绘超分后的图片\manifest.json`（idx / 源图名 / wall1080 文件名），批量脚本用 prompts.json 的
`name` 去找同名图。加图、改名都不会让 prompt 配到别人脸上。

## 铁律（每条都是拿时间换的，别绕）

| # | 规则 | 依据 |
|---|---|---|
| 1 | **Agnes 输出固定 704×1280**，没有分辨率参数 | 1080×1920 成品必须逐帧超分，这步不是可选 |
| 2 | **视频超分用 `--model=v3`**（realesr-animevideov3），别用 6b | 1.4 s/帧 vs 10.8 s/帧，7 条 35 分钟 vs 3.7 小时 |
| 3 | **静态图先归一到 1080×1920 再 4x** | 1600×2848 直出会让 tile 从 512 崩到 128，单张 >10 分钟 |
| 4 | **缝合必须用 `loop_seam.py`**（回绕索引） | 末帧落 A[N-1] 会把首末差从 15.61 推到 21.41 |
| 5 | **中间产物不进交付目录，也不进 `动态壁纸\`** | 704 原片、未缝合 `_1080` 落 `output/wallpaper` 草稿区，缝合交付后即删；`动态壁纸\` 是用户人工检查后的自留区，管线不写（2026-11-14 用户定） |
| 6 | **prompt 只开一个运动源，每个动作都要在原图里有出处** | 雪城放开 5 个源（含「雪雾流动」）→ 中段背景整片重绘成黑夜，摆幅 1.37x；紫蝶照文件名「咖啡」脑补「杯口冒热气」→ 实际是带吸管的奶茶杯，凭空冒烟 |
| 7 | **源图里有「正在进行」的动作，先改源图，别硬压 prompt** | 手持笔压在画板上＝正在画，模型必然让它动；4 版 prompt 约束只能压到「极轻微位移」，把笔从手里拿开后一次通过（摆幅 1.01x） |
| 8 | **验收只认 `verify_wallpaper.py`，不许另写指标** | 自造的「亮度摆幅 + loop 比」两项全绿，却漏掉背景整片重绘；skill 的 5 项一次性给全，跑一遍 20 秒 |

## prompt 怎么写（最容易翻车的一环）

写之前**先把原图放大看清楚**：桌上还是手里、咖啡杯还是奶茶杯、有没有吸管。
照着文件名猜物件，就会写出不存在的动作，模型会老老实实给你造出来。

### 先审源图，再写 prompt

判据只有一条：**源图里有没有「正在发生」的动作**。

- 手持笔压在画板上 = 正在画 → 模型必然让它动，加多少静止约束都只是**压制**（实测只能压到「极轻微位移」，肉眼仍看得出来）
- 手只是拿着杯子 = 没有进行中的动作 → 从未出现手部问题

处置是**重绘源图把动作语义消掉**，再拿新图生成。把笔从手里拿开：

```
her hand resting relaxed and open on the sketchbook, the paintbrush lying flat
on the sketchbook beside her hand, her hand completely at rest
```

改完手与笔完全静止，一次通过（摆幅 1.01x）。这段**故意不含「低头看」**，原因见下。

★ **改视线这条路走不通**：keyframe 模式首末帧被钉死成同一张源图，prompt 里写「低头看画板」
只会让模型折中——实测**根本没转头，只是把眼睛闭上了**。只要含
`gaze directed down` / `looking at` 语义，一律输出垂眼半睁；换成 `keeping her eyes wide-open …`
结果一样。**要改视线只能改源图**，代价是重绘会顺带把眼睛改坏（实测被改成半睁）。

★ **源图张嘴笑 → 视频里会「说话」**，必须追加面部冻结段（英文更稳）：

```
Her face is a perfectly frozen still photograph: the eyes, the eyebrows and the mouth
stay exactly in the same position as the photograph, held completely motionless like a
single captured instant, with the lips keeping the very same open smile frozen in place
and unchanged from beginning to end.
```

代价：表情被稳定成闭口微笑，与源图张嘴露齿不一致（历史批次已接受此取舍）。
**先确认嘴真的可见**——手托腮、捂嘴、侧脸都会挡住嘴，那种图「说话」风险天然低，不必加。

三段结构，缺一段都会漂：

```
① 镜头完全锁定：机位、焦距、构图、裁切全程不变，没有推拉摇移。
② 人物完全冻结：位置/大小/轮廓/姿态/手臂与手/脸部朝向/五官/视线/表情/
   发型走势/服装结构逐项列出，每一帧与原图一致；不转头、不起身、不改变姿态。
③ 唯一允许运动的元素只有：<一个运动源>。
```

四条硬规矩：

1. **只开一个运动源**。最多两个且要有主次。雪城原来写了「雪花 + 围巾 + 鬓边发丝 + 飘带 +
   雪雾流动」五个，模型分不清主次，直接把整片背景重算了一遍 —— 白天变成黑夜。
2. **光照要正向锚定**，写「全程保持通透的浅蓝天空、雪地原有高光，画面始终停留在日间亮度」，
   别写「不要变暗」（否定式是日夜漂移的根源，CLAUDE.md 坑 1）。
3. **物件状态正向描述**：「杯身、吸管与杯中液体保持静止，杯口清透无雾」，
   不要写「不要冒烟」。
4. **首末帧一致性靠 prompt 压不住**，别指望，统一用第 4 步的 `loop_seam.py` 缝合。
5. **别在 prompt 里点名背景元素**（2026-10-21 实测，同一张图连跑 4 条）：

| 写法 | 背景漂 |
|---|---|
| 点名 "night sky, moon, pagoda, clouds" 逐个锁定 | **93.9** ❌ |
| "nothing moves except 电弧 + hair sway"（不点名背景） | **81.1** ❌ |
| 交代 "sky, moon, clouds, pagoda" + 人物 full freeze | **56.7** ❌ |
| **"The illustration itself is frozen: … stay pixel-identical to this image" + "a barely visible sway of a few hair strands"** | **13.7** ✅ |

   规律：**点名背景 = 让模型去关注 = 顺手重画**。要锁背景就别列清单，
   一句 `pixel-identical` 概括整图；运动源收窄到「几缕头发」这种可数的最小单位，
   写 "hair and dress fabric sway"（两个部位）就会带出整段重绘。

## 六步

### 0. 自检（10 秒，别跳）

```bash
$PY "$SK/doctor.py"
```
12 项一次过完：CUDA、依赖、ffmpeg、三个超分模型、ComfyUI 是否在线、Agnes 凭据、
四个业务目录、磁盘余量、manifest。退出码非 0 就别往下跑——昨天两次卡住都在这里。

### 1. 静态图超分（走 ComfyUI API）

**源图发灰/蒙雾先洗一遍再超分**（GPT Image 出图暗部 P1 能到 0.34，整张图没有纯黑）：

```bash
# 温和档，别用默认 --black 0.5（会变暗、发艳）
$PY "$SK/image_tone_fix.py" --src "$P/待超分壁纸" --dst "$P/../tone_fix_1021" \
    --luma-only --black 0.15
$PY "$SK/bench_cleanliness.py" "$P/待超分壁纸/某张.png" "$P/../tone_fix_1021/某张.png"
# 判据：亮度均值几乎不变、暗部 P1 明显下降、饱和度不该大涨
```
洗完把 `--src` 指向洗过的目录再超分。**这批 1020 没洗**——源图本身干净就别多这一步，白损画质。

```bash
# 前置：ComfyUI 在跑（curl --noproxy '*' 127.0.0.1:8188/system_stats；冷启动 2~8 分钟）
$PY "$SK/upscale_wallpapers.py" "$P/待超分壁纸"      # --out= 改输出目录，--force 重跑
```
- 归一 1080×1920 → anime_6B 4x → LANCZOS 出两档：`input/wall1080_XX.png`（喂 Agnes）+ 2160×3840 成品
- 落 `$P/重绘超分后的图片/{原名}_4K_upscaled.png`，并写同目录 `manifest.json`
- **已有 4K + wall1080 的自动跳过**（7 张重跑不再白烧 16 分钟）
- 单张 70~300 秒波动（显存碎片，**ComfyUI 不打印 OOM 日志**），7 张约 16 分钟

### 2. Agnes 生成 8 秒

```bash
$PY "$SK/run_wallpaper_batch.py" --dry-run     # 先核对「哪条 prompt 配哪张图」
$PY "$SK/run_wallpaper_batch.py"               # 全部；--only=1,3 挑着跑；--seconds=8
```
- **开跑前一定 `--dry-run` 一次**：打印 idx / 图 / 名称 / 来源，配错一眼能看见，不用等 40 分钟
- prompt 在 `scripts/prompts.json`，**按画面元素定制**（雪飘/星闪/蝶翅/发丝轻摆），别用统一模板；
  写法见上面「prompt 怎么写」，**每个动作都要能在原图里指出来**
- 输出 704×1280 / 192 帧 / 8.032s，单条 250~435 秒
- 内置 503/429 重试；**不要绕过它直接调 `gen_wallpaper_motion.run()`**，会丢条
- 草稿区已有同名 `_wallpaper.mp4` 的默认跳过，`--force` 强制重跑
- 落 `$WK/{原名}_wallpaper.mp4`（草稿区，交付缝合后删）

**生成完立刻验，别急着超分**：

```bash
$PY "$SK/verify_wallpaper.py" "$WK"    # 原片只验帧数 + 亮度摆幅
```
摆幅 **≥1.15 就重跑这一条**（Agnes 约 1/3 概率翻车，实测同 prompt 三次里出过一次
帧 105~109 亮度掉到 36 的黑片）。超分要 5 分钟/条，等超完才发现白天变黑夜就白跑了。

### 3. 视频超分（独立进程，与第 2 步并行）

```bash
$PY "$SK/upscale_video.py" --model=v3 --out="$WK" \
  "$WK/xxx_wallpaper.mp4" ...
```
- 链路 704×1280 → 4x 2816×5120 → LANCZOS 1080×1920，**overlap+feather** 拼 tile
- 1.4 s/帧，192 帧约 4.8 分钟/条；已有 `_1080.mp4` 默认跳过，`--force` 重跑
- 先写 `.part.mp4` 再改名：Ctrl-C / 被杀都不会在目录里留下半截文件
- **不进 ComfyUI 队列**：Agnes 只是在等云端 HTTP，GPU 空转，两条线必须并行

### 4. 循环缝合

```bash
$PY "$SK/loop_seam.py" "$WK/xxx_wallpaper_1080.mp4" \
  "$P/comfyUI生成的动态壁纸/xxx_wallpaper_1080x1920.mp4" --n=12
```
- 首末帧差 15.61 → **0.71**，帧数 / 8.000s / 24fps 全不变（不牺牲时长）

### 5. 验收（必跑，别跳）

```bash
$PY "$SK/verify_wallpaper.py"                    # 扫交付目录（默认 8 秒片判据）
$PY "$SK/verify_wallpaper.py" "某个.mp4" ...      # 或指定文件
$PY "$SK/verify_wallpaper.py" --seconds=4 ...     # 4 秒片（107 帧）换判据
```
一次输出 首末差 / 帧间差 / 亮度摆幅 / **背景漂移** / 接缝比 / 时长 / PASS|FAIL，退出码非 0 即存在不合格项。
宽度 <1080 的自动按「原片」只验帧数 + 摆幅，所以拿它扫草稿区（`$WK`）也安全。
源图不是 9:16（如 1:2 双联图拆分出 1080×2160）时加 `--size=1080x2160`，否则卡尺寸。

红线：**尺寸 1080×1920、192 帧、8.000s、首末差 <1.5、帧间差 1.0~8.0、
亮度摆幅 <1.15、背景漂移 <25、接缝比 <1.5**。
首末差 >2 = 缝合没生效（循环会闪）；相邻帧差 <1.0 = 画面死板（运动没做出来）；
摆幅 ≥1.15 = 光照漂移（1.35 以上往往就是白天变黑夜），回第 2 步改 prompt 重跑；
**背景漂移 ≥25 = 天空/远景被整片重画**（见下方「全局指标为什么不够用」）；
接缝比 ≥1.5 = tile 拼接露线，检查 `upscale_video.py` 的 feather 分支。

#### 全局指标为什么不够用（2026-10-21 实测）

背景整片重绘时，**上面四个全局指标可以全部落在红线内**：左雷那片 首末差 0.62 /
帧间 3.96 / 摆幅 1.09 / 接缝 1.00 全过，但顶部 0-30%（天空、月亮、塔）相对首帧偏离
**38.94**，全图变化量的 94% 都在这一带 —— 亮度均值被人物和云海平均掉了。

`背景漂移` = 顶部 0-30% 相对首帧的**最大**灰度偏离（352 宽降采样后算）。
基线：7 条合格片 5.6~18.7；问题片 38.9~56.7。阈值 25 卡在中间，零误杀。

**Agnes 靠 prompt 锁不住背景**吗？部分能。同一张左雷图连跑 4 条：点名背景元素的写法
背景漂 56.7~93.9，换成「整图 pixel-identical + 只让几缕头发微动」后降到 **13.7**（进红线）。
写法见上面「prompt 怎么写」第 5 条。**先按那个写法重跑 2~3 条挑最小的**，
别急着上遮罩。

`freeze_top.py` 是**最后手段，且有硬限制：人物头部/发丝不能伸进冻结带**。
实测教训：左雷图紫发从 y≈8% 一直铺到 55%，冻死顶部 30% 后出现「上半头发静止、
下半头发在动」，头部整体状态不连贯，被打回。只有「画面顶部是纯天空/纯远景、
人物整体在 30% 线以下」时才可用：

```bash
$PY "$SK/freeze_top.py" "成片.mp4" "输出.mp4" 0.30 0.08   # (top, feather)
```
用它之前先抽一帧量人物头顶的 y 坐标，小于 top 就别用。

**数值过了不代表能交付**：嘴在动、眨眼、手指抽动这类局部缺陷，全局指标照样全绿（好坏片几乎重合），
只能抽帧看。**1fps 抽 8 帧**，别只抽 4 帧——4 帧会跳过小幅往复动作的波峰：

```bash
ffmpeg -y -i "成片.mp4" -vf "fps=1,scale=300:-1,tile=4x2" -frames:v 1 out.png
```

ROI 裁剪坐标**不能照搬上一批**：换批图角色位置就变，照搬会裁到天空。先抽一帧全图目视定位头/手，再定 crop。
成片名含中文时先复制成 ASCII 名再喂 ffmpeg。

## 横版管线（4:3 桌面壁纸，2026-11-05 建）

竖版是 9:16 / 1080×1920；横版是 4:3 / **2560×1920**，两条互不干扰（不同 prompt 文件、不同中间区、不同交付目录）。

```bash
P="E:/doc/Picture/壁纸/GPTImage2"
MID="$P/动态壁纸_横版"; OUT="$P/comfyUI生成的动态壁纸_横版"
```

| 步 | 命令 | 说明 |
|---|---|---|
| 1 首帧 | `landscape_prep.py` | 吃 `重绘超分后的图片\*_4x.png`（横版 4x 成品已存在，不用再走 ComfyUI）→ `input/land_01.png` |
| 2 生成 | `run_wallpaper_batch.py --seconds=8 --aspect=4:3 --prompts=…prompts_landscape.json --manifest=…manifest_landscape.json --mid="$MID"` | Agnes 4:3 720P 出 **960×720** |
| 3 原片验收 | `verify_wallpaper.py --source <mp4>` | 横版原片宽 960，不加 `--source` 会被当成成片卡尺寸 |
| 4 超分 | `upscale_video.py --model=v3 --target=2560x1920 --out="$MID" <mp4>` | 产物名带 `_2560x1920` |
| 5 缝合 | `loop_seam.py "$MID/x_2560x1920.mp4" "$OUT/x_2560x1920.mp4" --n=12` | |
| 6 验收 | `verify_wallpaper.py --size=2560x1920 --tile-src=960x720 "$OUT"` | `--tile-src` 让接缝比按 960 宽的 tile 步长算 |

**队列满时别用批量脚本硬等**：`run_wallpaper_batch.py` 的 503 退避是 60s/次、只重试 5 次，
实测 5 分钟抢不到一个空档就整条 FAIL。改用：

```bash
$PY workflows/quick_agnes_retry.py --image land_01.png --seconds 8 --aspect 4:3 --no-last \
    --prompt-file <完整 prompt 文本> --interval 3 --tries 2
```

3 秒一抢，实测 20~170 秒内必中。产物落 `output/wallpaper/{stem}_4K_upscaled_wallpaper.mp4`，
再挪进 `$MID` 改成 `{原名}_wallpaper.mp4`。

**横版的运动量天然比竖版低**：同一套指标，竖版 xuzhao 帧间 1.27，横版这两张只有 0.4~0.5。
原因是画面里可动面积小（人物占中央、四周是空旷光雾），不是超分或缝合的问题。

**1105 批次是已接受的取舍**：`85b240ec` 帧间 0.53、`876f11b4` 0.41，用户明确「就这样用」。
跑第 6 步会报 `FAIL 相邻帧差`，**这是预期结果，不要为了变绿去改 1.0 这条红线**——
它同时也是竖版的唯一「画面死板」闸门。真要更多运动，走换源图（挑本身有风/雨/飘落的图），
或者对静态图做程序化推拉+光点叠加，别动判据。

已排除的原因（5 轮实测）：换 prompt（4 版，含横版专用、全画面光尘）、
换帧模式（首末帧都传 0.11 → `--no-last` 0.46）、换 seed（7 号 0.36）。
Agnes 对「全身静态坐姿 CG」给不出更多运动，0.4~0.5 就是上限。

## 一键跑

`bash "$SK/run_v3_all.sh"` —— 超分 + 缝合串联，中间与成品分路径。
只适合「已有 704 原片」的场景；脚本自己按**宽度 704** 挑原片，不会误吃目录里的历史成片。
已有产物默认跳过，`FORCE=1 bash ...` 全部重跑。

## 常见故障

| 现象 | 根因 | 处置 |
|---|---|---|
| `curl` 报 os error 10061 | 代理拦了本地请求 | 加 `--noproxy '*'`，别急着重启 |
| 批量 `fail=1` 但没报错 | 503 绕过重试 | 用 `run_wallpaper_batch.py`，别直调 `run()` |
| 超分单张卡 10 分钟 | 源图太大没归一 | 先缩 1080×1920（第 1 步脚本已内置） |
| 循环播放闪一下 | 没缝合 | `loop_seam.py` |
| 日志 20 分钟不动 | `tee` 缓冲 | 看产出文件体积，别信日志尾 |
| **背景中段变黑夜 / 整体忽暗忽亮** | prompt 开了多个运动源，背景被整片重算 | 收敛到 1 个源 + 正向锁定白昼光照，重跑该条 |
| **背景看得出在变（云/月亮/塔位移），但摆幅帧间全绿** | 全局指标被人物和特效应平均掉，背景是局部重绘 | 看 `背景漂` 列；≥25 直接 `freeze_top.py 0.30 0.08` 焊死顶部，别再赌重跑 |
| **验收全 PASS 但肉眼觉得背景在动** | 自造指标只有亮度 + loop 比，漏了首末差/帧间差/背景带 | 跑 `verify_wallpaper.py`，再 `bg_drift.py` 分带看是背景还是人物 |
| **凭空多出烟雾 / 热气 / 粒子** | prompt 里写了原图并不存在的元素 | 放大原图核对物件（杯子有没有吸管、在手里还是桌上），删掉该描述重跑 |
| **单条亮度摆幅 >2，某几帧几乎全黑** | Agnes 随机翻车，与 prompt 无关 | 同 prompt 直接重跑，实测三次里会中一次 |
| 改了 prompt 却没重生成 | 已有 `_wallpaper.mp4` 被跳过 | 加 `--force` |
| 目录里冒出 `.part.mp4` | 上次超分被中断 | 直接删；重跑会自动重建 |
| 历史 mp4 被当成原片重超分 | 草稿区混着老批次 | 一键脚本已按 704 宽过滤；别自己改成 `*.mp4` 通配 |

### 排查顺序（别凭感觉）

先量分段亮度：`第 0/32/64/.../160 帧的平均灰度`。
- 中段掉下去又爬回来 → prompt 的问题，改 prompt
- 某几帧突然掉到个位数 → 随机废片，原样重跑
- 单调下滑 → 参考图/首帧本身有问题，先查源图
- 只有手/眼/嘴在动，亮度完全正常 → **回源图找「进行中的动作」**，堆 prompt 约束没用

## 环境

- GPU GTX 1650 Ti / 4GB：**FP16 会输出 nan**，一律 FP32；别同时跑 SD 生图（必 OOM）
- 全链路 rgb24（ESRGAN 按 RGB 训练），ffmpeg `D:\dev\ffmpeg-5.0-essentials_build\bin\ffmpeg.exe`
- cv2 读中文路径必须 `imdecode + np.fromfile`
