# 手机动态壁纸管线 · 项目说明

9:16 动漫竖图 → 图片超分 → Agnes 生成短片 → 质检 → ESRGAN 视频超分到 1080×1920 → 交付。

**日常跑流程先加载 `.workbuddy/skills/wallpaper-pipeline/SKILL.md`**（六步命令 + 铁律 + 故障表）。
本文只留硬规矩和速查表。详细推导、实测数据、历史批次见 `docs/pipeline-pitfalls.md`，
项目全貌（目录、脚本、配方、资产）见根目录 `PROJECT_MAP.md`。

全程用 `E:\dev\anaconda3\python.exe`（有 torch + spandrel），托管版没装 torch。

---

## 做图前必看（硬规矩）

任何出图任务，动手前按顺序看这三样，缺一样就等着返工：

1. **参考图** —— `ls workflows/refs/`，看有没有现成角色图，索引在 `workflows/refs/README.md`。
   别现场裁脸，也别以为 `characters.json` 就是资产清单（它只有文生图标签，不含图）。
2. **模型选型** —— `.workbuddy-ai/memory/MEMORY.md` 的「模型选型」段：
   文生图用 **Krea**，图生图复刻已有角色用 **Qwen**（魔搭的 krea 通道**会静默丢弃 `--ref`**，
   传了等于没传 —— 走 krea 想要一致性只能靠提示词把角色特征写死）。
3. **参数边界** —— `docs/modelscope-api-image-models.md`：尺寸宽高各 `[64,2048]`、
   魔搭通道**挂多个 LoRA 只有第一个生效**（实测）、`--style` 默认值是「原神」会静默前置风格骨架。

**复刻已有角色必须传两张 `--ref`：全身图 + 脸部特写。** 只传全身图会让脸型幼态化——
全身图里脸往往只有 200×200 像素，模型提取不到五官就按默认萌系审美补全成大眼圆脸短下巴。

---

## 出图通道（硬规矩）

**禁止用宿主内置的 ImageGen 生图工具。** 它走 WorkBuddy 云端、按次扣积分、右下角还会烧一个
「AI生成 / WORKBUDDY」水印，和本项目的产出规格无关。要出图只走这两条：

| 通道 | 入口 | 密钥字段 |
|---|---|---|
| 魔搭 API-Inference | `workflows/modelscope_draw.py` | `.local_keys.json` 的 `modelscope` |
| Agnes Image 2.5 | `workflows/agnes_draw.py` | `.local_keys.json` 的 `agnes_api_key` / `gitee_token` |

两家都要先「参考图 + 角色特征写死」双声明，一致性才立得住。密钥缺失时**先问人**，不要换工具顶替。
凭据统一放 `workflows/.local_keys.json`（已 gitignore），参数为空时脚本和节点都从这里兜底读取。
各通道的参数细节与坑见 `docs/pipeline-pitfalls.md`。

---

## 硬件约束（GTX 1650 Ti / 4GB）

1. **Vulkan 不可用** —— ncnn-vulkan 系列（realesrgan / Real-CUGAN / waifu2x）别试。
2. **FP16 不可用** —— ESRGAN 半精度输出 nan 且更慢，一律 FP32。
3. **显存不是瓶颈，算力才是** —— 704×1280 做 4x 峰值仅 1.3GB，但慢；**tile 越大反而越慢**，别调。
4. **无 Tensor Core** —— 不支持 fp8 与原生 bf16。本地出图只能走 SD1.5；
   SDXL / Flux / Z-Image 不要考虑。

其他：`wmic` / `reg` 被禁；PowerShell stdout 常回显为空；查硬件用 `nvidia-smi`。

---

## 流程速查

| 步 | 命令 | 关键参数 |
|---|---|---|
| 0 自检 | `python .workbuddy/skills/wallpaper-pipeline/scripts/doctor.py` | 12 项一次过 |
| 1 静态超分 | `workflows/image_upscale.py --src <目录> --dst <目录>` | anime_6B，输出 2161×3840 |
| 2 生成 | `workflows/batch_live_wallpaper.py --images <图> --seconds 8 --retries 1` | **必须带 --images 和 --seconds** |
| 3 视频超分 | `workflows/wallpaper_upscale.py --video <mp4> --model realesr-animevideov3.pth --target 1080x1920` | v3 比 6B 快 10 倍 |
| 4 缝合 | `scripts/loop_seam.py`（skill 自带） | 回绕索引，首末差 15.6→0.7 |
| 5 交付 | `workflows/deliver_wallpaper.py --dest <目录> --frames 192 --filter <关键字>` | 分辨率硬编码 1080×1920 |

Agnes 生成走远程 API 不占 GPU，**应与视频超分并行跑**（1020 批把 38 分钟生成和 35 分钟超分完全重叠）。

---

## 铁律

1. **prompt 只能写肯定式**。否定词（`no sunset, no night`）反而把概念灌给模型，摆幅 2.6x → 1.0x。
2. **Agnes 约 1/3 概率翻车**。同图换 3 个 seed：1.01x / 1.08x / 3.97x。单发碰运气必翻车，用 `regen_candidates.py` 多出候选。
3. **`--retries` 必须 ≥1**，否则完全不验证（`--retries 0` 时旧版还会误打印「无问题」）。
4. **`--images` 必须显式指定**，否则 `input/` 里历史素材会全部重跑。
5. **别用 `--all`**，会扫到已交付旧批次全部重跑（曾白搭 3 小时），一律 `--video` 逐个指定。
6. **视频超分用 `realesr-animevideov3`，静态图用 `anime_6B`**。v3 快 7.7~10 倍，1080p 手机屏看不出；静态图是一次性成本，值得用 6B。
7. **循环缝合末帧必须落在 A[0]**，用回绕索引 `head[(k+1) % n]`；写成停在 A[N-1] 会让首末差从 15.61 涨到 21.41。
8. **Agnes 输出固定 704×1280**，没有分辨率参数，`seconds` 只控时长。所以逐帧超分不是可选项。
9. **局部缺陷只能目视查**。摆幅 / dHash 抓不到「嘴在动」「眼睛画歪」，要 1fps 抽 8 帧裁 ROI 看（4 帧会跳过小幅往复）。
10. **判定日夜漂移要跟视频自己的第 0 帧比**，跟原图比抓不住「白天→变夜→回白天」的中途凹陷。

---

## 核心资产：prompt

**整个流程最关键的一项，别改坏。**

```
A seamless cinemagraph loop rendered from this exact photograph. Locked-off static
camera with absolutely no camera movement. The scene remains in one single continuous
light for the entire clip: exposure, white balance, colour temperature and background
brightness stay constant and identical in every frame, exactly matching this photograph.
The atmosphere is completely still and unchanging. The only movement present is an
extremely subtle natural motion of the hair and the fabric. Perfect seamless loop.
```

---

## 目录与交付

```
E:\doc\Picture\壁纸\GPTImage2\
├── 待超分壁纸\              入口：待超分的原图
├── 重绘超分后的图片\        交付：*_4K_upscaled.png（2161×3840）
├── comfyUI生成的动态壁纸\    交付：成片 mp4（1080×1920 / 192 帧）
├── 动态壁纸\                用户自留区：人工检查过的成片由用户自己放，管线不写这里
└── 已超分壁纸\              历史区
```

- `output/` 只是产物落盘目录，**ComfyUI 运行时不读**，清空不影响功能。
  但 `deliver_wallpaper.py` 从这里读源，清空后无法重新交付。
- 管线中间产物（704 原片 / 未缝合 _1080）走 `D:\space\ComfyUI\output\wallpaper`，缝合交付后即删。
- `deliver_wallpaper.py` 的期望分辨率硬编码 `1080×1920`，`--frames` 可调、分辨率不可；
  要交付 4K 必须先改脚本。

---

## 详细档案

| 想看什么 | 去哪 |
| --- | --- |
| 出图通道参数细节、LoRA 实测、踩坑档案 | `docs/pipeline-pitfalls.md` |
| 横版管线（4:3 / 16:9）与实测基准 | `docs/pipeline-pitfalls.md` |
| 模型能力矩阵与参数边界 | `docs/modelscope-api-image-models.md` |
| 出图风格配方与 LoRA 触发词 | `docs/modelscope-lora-styles.md` |
| 项目目录、脚本清单、资产 | `PROJECT_MAP.md` |
| 模型选型、审美偏好、返工教训 | `.workbuddy-ai/memory/MEMORY.md` |
