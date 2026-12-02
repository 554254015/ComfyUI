# 项目地图

`D:\space\ComfyUI` 一个 checkout 干两件事：跑 ComfyUI 本体，和一套本地二次元壁纸管线。
这份文件说明东西都在哪，不用翻目录找。

## 目录

| 路径 | 装什么 |
| --- | --- |
| `comfy/` `comfy_extras/` `comfy_api_nodes/` | ComfyUI 本体（模型实现、节点、推理），改动规则见 `AGENTS.md` |
| `custom_nodes/` | 自定义节点：`agnes_video`（Agnes 视频）、`modelscope_inference`（魔搭生图）、`scnet_minimax_h3`（MiniMax-H3 视频） |
| `workflows/` | **壁纸管线的全部脚本与配方**，见下表 |
| `workflows/refs/` | **角色参考图库**，按角色分目录，索引见 `workflows/refs/README.md` |
| `docs/` | 模型能力、LoRA、社区经验等文档 |
| `tools/` | 一次性小工具（bead_anim / motion_analyze / shutdown_when_done） |
| `scripts/` | 早期图像处理脚本（抠图、动画、透视），多数已不用 |
| `output/` | 产物。`output/modelscope/` 生图落盘，`output/wallpaper/` 交付目标 |
| `input/` | 输入素材（用户自攒壁纸、临时参考图） |
| `.workbuddy-ai/memory/` | 项目记忆：`MEMORY.md` 长期笔记 + 每日日志 |

## 出图与管线脚本

| 脚本 | 干什么 | 关键点 |
| --- | --- | --- |
| `workflows/modelscope_draw.py` | 魔搭 API 生图 | `--model qwen/krea/h3/moss`、`--ref`、`--lora`、`--style`（默认「原神」骨架） |
| `workflows/agnes_draw.py` | Agnes Image 2.5 生图 | 参考图必须先裁成输出比例，否则人物拉长 |
| `workflows/chat_draw.py` | 本地 SD1.5 生图 | 仅 512×896，需 `--hires` 再超分 |
| `workflows/image_upscale.py` | 静态图超分 | anime_6B，输出 2161×3840 |
| `workflows/batch_live_wallpaper.py` | 批量生成动态壁纸 | 必须带 `--images` 和 `--seconds` |
| `workflows/wallpaper_upscale.py` | 视频超分 | v3 比 6B 快 10 倍 |
| `workflows/deliver_wallpaper.py` | 交付 | 分辨率硬编码 1080×1920 |
| `workflows/lora_probe.py` | LoRA 效果对照测试 | 固定 seed 四组对照 |
| `workflows/style_match.py` / `roi_check.py` / `regen_candidates.py` | 风格比对、局部检查、候选重生成 | |

## 配方与文档

| 文件 | 内容 |
| --- | --- |
| `workflows/prompt_style_anime_cg.md` | 画风骨架、光影词作用范围、术语投放 |
| `docs/modelscope-api-image-models.md` | 四模型能力矩阵、参数边界、LoRA 验证方法 |
| `docs/modelscope-lora-styles.md` | 官方 LoRA 与触发词 |
| `docs/pipeline-pitfalls.md` | **踩坑档案、出图通道参数细节、横版管线、实测基准、历史批次** |
| `docs/comfyui-image-model-community-tips.md` | 社区经验 |
| `.workbuddy-ai/memory/MEMORY.md` | 模型选型定稿、用户审美偏好、返工教训 |
| `.workbuddy/skills/wallpaper-pipeline/SKILL.md` | 六步命令 + 铁律 + 故障表 |

## 资产与凭据

| 位置 | 内容 |
| --- | --- |
| `workflows/refs/<角色>/` | 角色参考图，脸图与全身图分开存 |
| `workflows/characters.json` | 23 个角色的文生图标签，**不含参考图** |
| `workflows/.local_keys.json` | 密钥：`modelscope` / `agnes_api_key` / `gitee_token` / `scnet_api_key`（已 gitignore） |

## 做图前必看

按这个顺序，缺一步就返工：

1. **参考图** —— `ls workflows/refs/`，看有没有现成角色图。别现场裁。
2. **模型选型** —— `MEMORY.md` 的「模型选型」段：文生图用 Krea，图生图复刻已有角色用 Qwen。
3. **参数边界** —— `docs/modelscope-api-image-models.md`：尺寸 `[64,2048]`、LoRA 挂多个只有第一个生效、
   Krea 的 `--ref` 会被魔搭通道**静默丢弃**（实测），而 Qwen 能锁角色。
4. **复刻角色** —— 传「全身图 + 脸部特写」两张 `--ref`。只传全身图会让脸型幼态化，
   因为全身图里脸往往只有 200×200 像素，模型提取不到五官就按默认萌系审美补全。
