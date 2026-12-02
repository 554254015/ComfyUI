# ComfyUI 生图模型社区技巧汇总

2026-11-25 通过元宝搜索（so.qq.com，公众号分类）+ WebSearch 汇总。
四个模型：Qwen-Image-2.1-Turbo / Krea-2-Turbo / MiniMax-H3-Image / MOSS-Image-SFT。

**先看 applicability**：社区文章几乎都讲**本地部署 ComfyUI**（模型权重 + 自定义节点），
而本项目走的是**魔搭 API-Inference 通道**（远程生图 + 本地超分）。
两者参数体系不同，下文每条都标注了「API 可用 / 仅本地」。

## 一、跨模型通用技巧

### 1. 先反推提示词，再文生图（API 可用，强烈推荐）

来源：知乎《ComfyUI-46：看图反推提示词再文生图的 MOSS 工作流》(myWorkflow-v8)。

**核心思路**：想要「照参考图的感觉再出一批」，不要直接图生图（容易把脸和道具熔掉），
而是先用视觉语言模型把参考图**翻译成详尽提示词**，再喂给文生图。

```
参考图 → VLM 反推提示词 → 人工改词 → 文生图 → 一批候选
```

原文链路：`LoadImage → llama_cpp_model_loader / llama_cpp_parameters /
llama_cpp_instruct_adv → easy showAnything（预览）→ CLIP 编码 → KSampler → SaveImage`。

**本项目的对应做法**（无需本地 VLM）：
- 用 WorkBuddy/AI 直接看图写词，或
- 魔搭 API 的图片编辑模型（H3/Qwen）做「描述这张图」——但注意这消耗魔粒且可能加工画面
- 反推词出来后走 `modelscope_draw.py --prompt`，或接 MOSS prompt enhancer 扩写

原文三条经验：① 提示词先让模型起草、人再改；② 加速节点最后再开，先跑通基础链路；
③ 参数（种子/步数/分辨率/模型名）钉在工作流 JSON 里，便于复现。

### 2. 提示词增强 / 扩写（部分 API 可用）

- **MOSS Prompt Enhancer**：已装到本项目 `skills/moss-image-prompt-enhancer/`，
  把一句话扩成 caption 或 Layout JSON（纯本地、无网络）。API 通道只能吃纯文本，
  所以 **Layout JSON 在魔搭通道未验证**（ComfyUI 原生 MOSS 节点可用，见下）。
- **H3 官方 Context-IR / H3-Image-PE**：官方承认短 prompt 直接出图质量差，
  产品级质量依赖先把短句扩成极详细英文描述。魔搭 API 通道没有这个预处理，
  等价于「裸跑」，所以 H3 在魔搭上的效果低于官方产品——这是模型卡里写明的。
- **Krea 双采样 + 提示词增强 + 画质 LoRA**（公众号「Comfyui 创享圈」）：
  文章只有营销描述，无具体节点名/参数，且核心是本地 LoRA，API 通道无法复现。

### 3. 负向提示词要拆开处理（仅本地）

PHP 中文网那篇的要点：正负提示词各自接独立的 CLIP Text Encode 节点，
别用一个节点拼接再切分——模型不会按拼接方式读，会让负向约束失效。
API 通道直接传 `negative_prompt` 字段，不受此影响。

## 二、分模型技巧

### Krea-2-Turbo

**画质增强三件套**（公众号高频出现，均为本地部署方案）：
- **双采样器**：基础 8 步后再接一段采样，提升精细度；公众号教程称能减少「糊图、细节丢失、色彩断层」
- **画质 LoRA / 风格 LoRA**：
  - 官方 9 款风格 LoRA（动漫/绘画/摄影/抽象）
  - 社区：`UltraReal Krea2 LoRA`（去 AI 脸/皮肤纹理）、`Krea2 Afterlight LoRA`（电影暖调）、
    `CC 系列人像 LoRA`、`Mugi 画师风`（你 11-17 用过，见 memory/2026-11-17.md）
  - 加载节点：`Power Lora Loader (rgthree)`
  - ⚠️ **魔搭 API 通道的 `loras` 参数实测无效**（固定 seed 对照逐像素相同），见 2026-11-25.md
- **comfyui-krea2edit 插件**（Identity Edit，保身份指令编辑）：
  本地插件，双通道设计（外观通道走 VAE latent，语义通道走 Qwen3-VL）。
  三个旋钮：
  - `ref_boost`：参考图黏性，默认 **4.0**（官方推荐），>10 过度复制，<1 更自由；
    双图模式第二个旋钮 `ref_boost_a` 保持 1.0，可用 `ref_boost_mask` 只锁脸
  - `grounding_px`：读指令时原图缩放的最长边，训练区间 384–768，默认 768；
    人物优先试 1024；构图分裂就降到 512
  - `fit_mode`：`fit`（默认，v1.2 权重）/ `crop (legacy)`（v1/v1.1 旧权重）
  - 通用红线：输出 ≤2MP，双人物参考 ≤1.5MP
  - 调参口诀：像不像调 `ref_boost`，听不听指令调 `grounding_px`，糊/拉伸看 `fit_mode`
  - **这些旋钮在 API 通道全部不存在**，只能本地部署时用

**去 AI 脸技巧**（公众号「程序员野区」）：换 VAE + UltraReal LoRA + 皮肤纹理 prompt。
API 通道只能靠 prompt 描述（如 `natural skin texture, subtle pores, no plastic skin`）。

### MiniMax-H3-Image

- **原生 16MP / 6 步**是最大卖点，但魔搭 API 单边上限 2048，**发挥不出来**。
- 社区有 `minimax-h3-image-comfyui-workflows` 三档工作流（8/12/16GB 显存），
  8GB 卡靠分块流式加载也能出 16MP（最高 5472×3072），实测峰值 3.7GB 显存，
  但需要 24GB+ 系统内存和 38GB SSD，且要关掉提示词上采样器。
  三档同 seed 输出逐像素一致——小卡只是慢，不是降质。
- **16 张参考图**：官方模型卡支持，魔搭 API 的 `image_url` 数组理论也能传多张，
  但本项目实测只测过单图编辑；多图未验证。
- **提示词写法**：不要长篇大论，但「不要什么」不能省——
  「不要多余的手指、不要变形的文字、不要水印」能降翻车率。
  注意这与官方模型卡「negative_prompt 不支持」冲突：这里说的是**写进正向 prompt 的否定描述**。
- 社区节点：`closerAI minimaxH3-image-helper`（本地）。

### MOSS-Image-SFT

- **参数**（官方 + 社区一致）：50 步、CFG ~3.5（官方 3.0）、euler/simple、denoise 1；
  尺寸 16 倍数；`SkipLayerGuidanceDiTSimple` 的 `single_layers=22`（跳层引导，改善质量）；
  `TESpeedMoss` 步缓存加速（想稳先关）。
- **CLIP 类型**：`moss_image`，配 Qwen3.5 系文本编码器；VAE 用 Flux2 系。
- **ComfyUI 原生节点**：本项目 ComfyUI 已内置 `MOSSImageLayoutPrompt` +
  `CreateBoundingBoxes`（`comfy_extras/nodes_moss_image.py` / `nodes_bounding_boxes.py`），
  可以拖框做可视化排版，生成 MOSS Layout。这是**本地节点**，魔搭 API 通道用不上，
  但可以把生成的 JSON 贴进 `modelscope_draw.py --layout`（效果未验证）。
- **MOSS-Image V2**（2026-10-30 发布）：文字更清晰、WebUI 支持 Base 模型、LoRA 扩到四个。
  当前 API 通道模型 ID 仍是 SFT 版。
- **看图反推工作流**见上文通用技巧 1。

### Qwen-Image-2.1-Turbo

- 官方 8 步 / CFG=1，sigmas 随权重；社区技巧较少（相对新）。
- 魔搭 API 通道实测编辑保真最好（加帽子只动帽子），适合「改一处别动其他地方」。

## 三、结论：对本项目 API 管线真正有用的

1. **反推提示词 → 文生图**替代直接图生图（保脸/保构图最稳）——用 AI 看图写词即可，不需要本地 VLM
2. **提示词扩写**：MOSS enhancer skill 已装；H3 短 prompt 一定要扩写
3. **Krea 去 AI 脸**：只能靠正向 prompt 写 natural skin texture 之类，LoRA 在 API 通道无效
4. **MOSS Layout**：本地 ComfyUI 原生节点生成 JSON → 贴进 API 通道（未验证，值得试）
5. **本地插件（krea2edit / 双采样 / 画质 LoRA / 三档 H3 工作流）**：全部依赖本地权重，
   你这台 4GB 卡跑不动，且与你选定的 API+超分路线不符，不用折腾

## 来源

- 元宝搜索 so.qq.com 公众号分类，关键词「Krea2 ComfyUI 工作流 技巧」
- 知乎《ComfyUI-46：看图反推提示词再文生图的 MOSS 工作流》(2026-11-10)
- CSDN《comfyui-krea2edit 参数调优指南》(2026-10-29)
- 官方模型卡（见 docs/modelscope-api-image-models.md）
