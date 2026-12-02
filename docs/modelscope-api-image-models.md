# 魔搭 API-Inference 生图模型查阅

本项目通过 `custom_nodes/modelscope_inference` 节点调用魔搭 API-Inference 生图。
本文汇总四个已接入模型的官方说明与本地实测结论，供后续直接查阅。

**两种参数体系要分清：**

- **魔搭 API-Inference 通道**：四个模型共用一套统一参数（`model` / `prompt` / `size` /
  `seed` / `negative_prompt` / `steps` / `guidance` / `image_url` / `loras`），
  与模型官方原生 API 或本地 diffusers 部署**不是一回事**。
- **官方模型卡**：描述的是原生部署/官方 API 的行为，参数名、尺寸范围往往不同，
  不能直接套到魔搭通道上。下文两者分开记。

## 魔搭 API-Inference 通道（通用）

- Endpoint: `POST https://api-inference.modelscope.cn/v1/images/generations`
- 认证: `Authorization: Bearer <MODELSCOPE_SDK_TOKEN>`，token 在
  https://modelscope.cn/my/myaccesstoken 获取；账号需绑定阿里云账号并实名认证
- 提交后返回 `task_id`；再 `GET https://api-inference.modelscope.cn/v1/tasks/{task_id}`
  （请求头 `X-ModelScope-Task-Type: image_generation`）轮询，状态
  `PENDING` / `RUNNING` / `SUCCEED` / `FAILED`，`output_images` 为图片 URL 数组
- **★ 不要加 `X-ModelScope-Async-Mode: true`**（官方范例中原有此头）：
  2026-11-25 实测该头会把请求导向计费端点，返回 400
  `media inference requires execution parameters on the inference pricing endpoint`；
  去掉后同一请求立即恢复 200，且**仍是 task_id + 轮询**，行为不变。
  本项目的 ComfyUI 节点和 `modelscope_draw.py` 都已去掉该头
- 免费额度：注册用户每日约 2000 次，模型页标注本次调用消耗 1 魔粒，失败不扣费
- 参数要点：
  - `size` 格式 `1024x1024`（小写 x，不是百炼的 `1024*1024`）。
    **实测硬边界：宽高各在 `[64, 2048]`，不要求 16 倍数**（`1000x1001` 成功，
    返回图片就是 1000×1001，服务端不缩放）。超出报 400
    `width/height must be integer in [64,2048]`。
    注意官方模型卡写的 Qwen-Image `[64x64,1664x1664]` **不适用于魔搭通道**——
    实测 `2048x2048` 正常出图（约 6.7MB PNG）
  - **限制：9:16 竖屏壁纸出不了满尺寸**。`1536x2752`、`2752x1536` 都因单边超 2048 被拒。
    通道内最大竖屏约为 `1152x2048`（9:16）或 `1024x2048`（1:2）
  - `seed` 范围 `[0, 2^31-1]`，`0` 表示不指定
  - **限流**：短时间连续提交会触发 HTTP 429
    `We have to rate limit you for model ... consider other (commercial) API providers.`；
    属短时窗口，稍后自动恢复。批量出图要在节点/脚本里加退避重试，别并发猛提交
  - `image_url`: 数组，元素可为公网 URL 或 `data:image/jpeg;base64,...` data URL；
    本地 ComfyUI IMAGE tensor 由节点自动转 base64
  - `loras`: 文档说支持字符串（单个）或 dict `{"<id>": 0.6, "<id2>": 0.4}`，最多 6 个，
    权重和为 1.0。**★ 2026-11-29 复测：已生效**（推翻 11-25 的「无效」结论，疑似模型侧
    更新或当时 LoRA ID 写错）。判定方法与数据见下节「LoRA 验证」。
    **★ 2026-12-02 再测：挂多个时只有第一个生效** —— `--lora a --lora b` 与只挂 a 的产出
    逐位相同（五项量化指标一个不差），第二个被静默丢弃，权重调整也只影响第一个。
    官方文档说的「最多 6 个」在魔搭通道上不成立，**只挂一个**。
    官方 9 个 LoRA 及触发词见下表，触发词必须写进 prompt，缺了风格出不来
  - 返回图片 URL 需自行下载，节点已输出 IMAGE tensor 并存到 output 目录

官方完整文档：https://www.modelscope.cn/docs/model-service/API-Inference/intro

## LoRA 验证（Krea-2-Turbo，2026-11-29）

脚本：`workflows/lora_probe.py`（固定 seed 四组对照）。同一 prompt、seed=42、
1152×1536，逐像素比对：

| 对照 | mean diff | 改动像素 | 结论 |
| --- | --- | --- | --- |
| base vs base_repeat（同参数重跑） | **0.000** | 0.00% | 服务端 seed 完全可复现 |
| base vs lora_only | **44.89** | 99.95% | 传 `loras` 真实改变采样 → **LoRA 生效** |
| trigger_only vs lora_trigger | 56.86 | 99.98% | 带触发词时同样生效 |

关键前提是 seed 可复现（0.000），否则无法区分 LoRA 效果与随机性——上次判成「无效」
大概率就是缺这一步对照。

调用：`payload["loras"] = {"krea/Krea-2-LoRA-xxx": 1.0}`，多个则权重和为 1.0。
CLI 已封装：`modelscope_draw.py --lora id1,id2`（自动均分权重）。
**触发词必须写进 prompt**，不写基本看不出风格。

官方 9 个风格 LoRA（`krea/Krea-2-LoRA-*`）：

| LoRA | 触发词 | 观感 |
| --- | --- | --- |
| `softwatercolor` | `Art Deco watercolor style` | 真实水彩纸纹、湿画晕染，去 AI 味最狠 |
| `sunsetblur` | `ethereal motion blur style` | 极柔焦、烟雾感，饱和度飙到 108（原图 63） |
| `retroanime` | `Purple retro anime style` | 80 年代复古赛璐璐，粗黑线 + 紫调平涂 |
| `vintagetarot` | 见模型页 | 复古塔罗牌版画 |
| `rainywindow` | 见模型页 | 雨天窗景、水汽质感 |
| `neondrip` | 见模型页 | 霓虹流彩 |
| `dotmatrix` | 见模型页 | 点阵印刷 |
| `darkbrush` | 见模型页 | 高对比深色笔触 |
| `kidsdrawing` | 见模型页 | 儿童蜡笔手绘 |

**混用有效**：`softwatercolor + sunsetblur` 各 0.5 得到水彩纸纹 + 柔光，
边缘能量 14.9 最接近原图的 16.6（纯软水彩 23.4、纯柔焦 7.0、无 LoRA 10.5）。

## 四模型对照

| 模型 ID | 文生图 | 图生图 | 魔搭通道实测耗时 | 备注 |
| --- | --- | --- | --- | --- |
| `Qwen/Qwen-Image-2.1-Turbo` | 是 | 是 | 约 45s | 编辑保构图较好 |
| `krea/Krea-2-Turbo` | 是 | 是 | 约 30~45s | **★ 2026-12-02 实测：`--ref` 被静默丢弃**，传与不传产出逐位相同；图生图重绘背景的说法不准确，实际是参考图根本没进去 |
| `MiniMax/MiniMax-H3-Image` | 是 | 是 | 约 20~30s | 图生图倾向重构图 |
| `openmoss/MOSS-Image-SFT` | 是 | **否** | 约 20s | 传 `image_url` 直接 FAILED，节点已做前置拦截 |

耗时受队列影响，仅作量级参考。2026-11-25 实测。

---

## 1. Qwen/Qwen-Image-2.1-Turbo

模型页：https://www.modelscope.cn/models/Qwen/Qwen-Image-2.1-Turbo

**定位**：Qwen-Image-2.1 的加速检查点，7B 视觉生成架构，**8 步去噪**，
CFG=1，权重 BF16 约 32.49GB。文生图 + 图像编辑统一，官方主打文字渲染、
海报排版、透明通道图生成。许可证 Qwen Research License（商用需确认）。

**官方推荐参数（本地 diffusers）**：
- 加载: `QwenImage21Pipeline.from_pretrained(...)`，需 git 版 diffusers +
  `transformers>=5.17`（依赖 PR #14950 的 pipeline-configured sigmas）
- 步数: 8 步调度随权重保存并自动加载；单独设 `num_inference_steps` **不会**覆盖，
  要显式传 `sigmas`（其他调度未经验证）
- `use_kv_cache=True` 复用文本与参考图上下文
- 官方分辨率预设（远高于魔搭通道的 size 上限，本地部署才用得上）：
  `1:1` 2048×2048、`4:3` 2400×1792、`3:4` 1792×2400、
  `3:2` 2528×1696、`2:3` 1696×2528、`16:9` 2752×1536、`9:16` 1536×2752

**魔搭通道实测**：文生图、图生图均正常；图生图（Dog.png + 生日帽）保留狗与背景、
只加帽子，构图控制是四个模型里最稳的。

** prompt 提示**：官方示例都是极长的英文细节描述（主体、光影、构图、材质逐项写），
短 prompt 效果不如详细描述。这一条在魔搭通道同样适用。

## 2. krea/Krea-2-Turbo

模型页：https://www.modelscope.cn/models/krea/Krea-2-Turbo

**定位**：Krea 2 的蒸馏加速版，12B DiT，官方推荐 **8 步、CFG=0.0、mu=1.15**，
输出 2048×2048。基础版是 Krea-2-Raw。许可证 Krea 2 Community License，
要求部署方自行实现内容过滤。

**官方推荐参数（本地/原生）**：
- diffusers: `Krea2Pipeline`，`num_inference_steps=8`，`guidance_scale=0.0`
- 官方 CLI 示例: `--steps 8 --cfg 0.0 --mu 1.15 --width 2048 --height 2048`
- 官方模型卡定位为**纯文生图**（text-to-image）

**魔搭通道实测**：文生图正常；图生图也能用（官方卡没写），但会较大幅度重绘背景。
官方示例 prompt 喜欢把风格词放在末尾逗号后，如 `..., halftone texture`、
`..., impressionist painting, visible brushstrokes`——这种「细节描述 + 风格 tag」的
写法可直接借鉴。

**注意**：魔搭通道若传 `guidance`，Krea 官方是 CFG=0（无引导），
非必要时留空，让服务端用默认值。

## 3. MiniMax/MiniMax-H3-Image

模型页：https://www.modelscope.cn/models/MiniMax/MiniMax-H3-Image

**定位**：MiniMax H3 系列的开源图像生成/编辑统一模型，33.1B DiT（50 层），
**6 步蒸馏、无 CFG**，原生输出约 **16MP**（1:1 为 4096×4096，
9:16 为 3072×5472，21:9 为 6272×2688），最多支持 16 张参考图。
官方主打细节真实感与指令遵循。权重 BF16 约 68.65GB，本地部署门槛高。

**官方推荐参数（原生 API / 本地 SGLang）**：
- `num_inference_steps=6`、`guidance_scale=1`，其他值 HTTP 400
- `negative_prompt` **不支持**（会被拒绝）
- `min_generation_area` 默认 4194304（2048×2048），小于该值会在同比例大画布生成后缩回
- 官方完整质量依赖 **H3-Image-Context-IR / H3-Image-PE** 做 prompt 扩展：
  短 prompt 先扩写为极详细的英文描述并推荐画幅，再送入生成；
  本地直连 SGLang 不做扩展时质量会低于官方产品
- 编辑时参考图按上传顺序对应 prompt 里的 `<Picture 1>`、`<Picture 2>` ...

**魔搭通道实测**：文生图、图生图都通，`1024x1024` 正常出图。
图生图（Dog.png + 生日帽）保留了狗的主体，但背景重绘成户外场景——
**H3 倾向重构图**，要锁定背景需在 prompt 里明确写「保持背景不变」。
魔搭通道的 `negative_prompt` 能否生效未单独验证，建议不用。

## 4. openmoss/MOSS-Image-SFT

模型页：https://www.modelscope.cn/models/openmoss/MOSS-Image-SFT
中文用户指南（Base 版，SFT 参数略有差异）：
https://github.com/OpenMOSS/MOSS-Image/blob/main/USERGUIDE_ZH.md

**定位**：OpenMOSS 团队 5B 单流 DiT，MOSS-Image-Base 的 SFT 版。
主打**复杂文字渲染**（中英双语、自动布局）、JSON Layout 精准布局控制。
许可证 Apache 2.0。

**官方推荐参数（本地 diffusers，SFT 版）**：
- 采样 Flow-matching Euler，**Steps ≥ 50**，**CFG 3.0**（推荐 3.0~6.0），
  Shift 5.0，negative branch 跳层 index 22，negative prompt 默认空
- 尺寸必须是 16 的正整数倍；推荐总像素 1M / 1.5M / 2M，可外推 512×512 ~ 2K
- `pipe(prompt, height, width, num_inference_steps=50, guidance_scale=3.0,
  uncond_skip_layers=[22], generator=...)`；transformer/text encoder 用 BF16，VAE 用 FP32
- 关闭 SLG 会让图像更真实但可能细节崩坏

**Prompt 规范（中文指南要点）**：
- 英文训练量最多，推荐英文；也支持中文
- 推荐负面 tag：`nsfw, worst quality, bad anatomy, watermark, jpeg artifact`
- Tag 串顺序：Quality → Score → Meta → Year → Character → Series → Artist → General → 其他
- 文字排版：需要精确换行时在 prompt 里手动加 `\n` 或直接换行
- **JSON Layout（实验性）**：prompt 可直接传 JSON，`summary.caption` 写整体描述，
  `items` 逐项写 `label`/`caption`/`text`/`bbox`；`bbox_format: "yxyx"`
  （`[y_min, x_min, y_max, x_max]`），`bbox_coord_space: "abs_centralized"`
  （以画布中心为原点，1024×1024 画布范围 -512~+512）

**魔搭通道实测**：文生图正常（golden cat 出图正常）。
**不支持图生图**：传 `image_url` 返回 `FAILED`（`generate task failed`），
与该模型 `pipeline_tag: text-to-image` 一致。节点已加 `TEXT_ONLY_MODELS` 前置校验，
传图时直接抛可读错误。魔搭通道未暴露 SLG / uncond_skip_layers 参数，
布局 JSON 可作为纯文本 prompt 传入，效果未经实测。

### 官方 Prompt Enhancer Skill

仓库里带了一个 `moss-image-prompt-enhancer` Skill：
https://github.com/OpenMOSS/MOSS-Image/tree/main/skills/moss-image-prompt-enhancer

**它不是模型也不是在线 API**，是一份给 Agent 的 `SKILL.md`（创意扩写规范）+
`scripts/compile_prompt.py`（坐标编译脚本）+ `references/layout.md`（Layout 字段说明）。
不联网、不生图、无第三方 Python 依赖，输出只是可粘贴的 prompt 文本。

两种产物：
- **Caption**：一句想法扩写成详细英文散文式描述，输出 UTF-8 JSON
  `{"caption": "..."}` 后取纯文本
- **Layout**：针对海报/多面板/精确文字位置，先写人类可读的像素草稿 JSON
  （`bbox` 用左上角原点 `[x_min,y_min,x_max,y_max]`，尺寸须为 16 的倍数），
  再跑 `compile_prompt.py draft.json --output prompt.txt`，脚本校验越界并转换成
  MOSS 要的紧凑格式（整数 `abs_centralized` / `yxyx`，画布中心原点）
- 编译后 Layout 是**一行 JSON**，尺寸信息不在 prompt 里，需单独把 width×height
  填到生图节点；只有 MOSS 认这种格式，其他三个模型别贴

**价值**：MOSS 的文字渲染和 Layout 是强项但手写坐标易错，Skill 让 Agent 负责
创意决策（主体、文案、阅读顺序），脚本只负责坐标算术和序列化。
中文指南另提到「Layout Enhancer 微调 LLM」仍在研发中，当前只有这套 training-free 方案。

**本项目安装位置**：
- 源文件（agent 中立）：`skills/moss-image-prompt-enhancer/`
  （`SKILL.md` + `references/layout.md` + `scripts/compile_prompt.py` + `agents/openai.yaml`）
- WorkBuddy 项目级入口：`.workbuddy-ai/skills/moss-image-prompt-enhancer/` 是指向上面目录的
  Windows junction，两者同一份内容，改一处即可
- 调用脚本：
  `python skills/moss-image-prompt-enhancer/scripts/compile_prompt.py draft.json --output prompt.txt`
  （本机用 `E:/dev/anaconda3/python.exe`，无第三方依赖）
- 安全审计：纯本地 JSON 读写与坐标换算，无网络请求、无凭据读取、无删除操作，
  且拒绝输出覆盖草稿本身；2026-11-25 已验证越界坐标会被正确拒绝、合法坐标编译正确

## 节点使用速查

节点类 `ModelScopeImageGenerate`，输入：
- 必填: `prompt`、`api_key`、`model`（四选一下拉）
- 可选: `size`、`seed`、`negative_prompt`、`steps`、`guidance`、`loras`、
  `image`（IMAGE tensor，图生图）、`image_url`（公网 URL）、`filename_prefix`
- 输出: `images`（IMAGE tensor），同时存图到 ComfyUI output 目录

示例工作流: `workflows/modelscope_api_image.json`（api_key 留空，需手填或设环境变量
`MODELSCOPE_API_KEY`）。重启 ComfyUI 后节点才会加载。
