# 二次元厚涂 CG 风格提示词模板

来源：2026-12-01 从用户参考图（书店粉发少女）反推，魔搭 API 实测 3 场景一致。

调用：

```bash
E:/dev/anaconda3/python.exe workflows/modelscope_draw.py \
  --model qwen --style "" --size 1536x864 \
  --prompt "<风格骨架> + <场景槽位>"
```

## 风格骨架（固定，逐字复用）

```
detailed anime character illustration, Japanese commercial CG art,
soft thick-paint rendering with delicate skin and fabric shading,
glossy layered hair with bright rim highlights,
cinematic directional lighting with strong contrast and soft falloff,
shallow depth of field with blurred foreground,
richly detailed lived-in background,
subtle film grain, vivid clean saturated colors
```

## 场景槽位（替换部分）

```
Half-body shot of {人物外貌+服装}, {动作姿态}, {场景}, {光线方向与颜色}, {2~3 个背景道具细节}
```

要点：

- **必须写 `Half-body shot`**，否则人物缩成小景，失去参考图的人物主体感
- **光线写具体**：方向 + 颜色 + 作用对象，例如
  `warm golden afternoon light slanting across the shelf edges and her hair`
- **背景给 2~3 个具体道具**，比 "detailed background" 更能堆出繁复感
- **姿态写自然动作**，别写 `looking at viewer` / `smiling at camera`，那是最重的 AI 味来源

## 参数

| 项 | 值 |
| --- | --- |
| 模型 | `qwen`（Qwen/Qwen-Image-2.1-Turbo） |
| 横屏 | `1536x864`（16:9） |
| 竖屏壁纸 | `1152x2048`（9:16，通道上限） |
| 参考图 | 不传 `--ref`，纯文生图 |
| 风格预设 | `--style ""`，否则默认会拼进「原神」前缀 |

## 已实测场景

| 场景 | 人物 | 文件 |
| --- | --- | --- |
| 书店窗边 | 粉发少女，藏青马甲 | `output/modelscope/qwen_1201_102740394_01.png` |
| 雨夜便利店 | 银蓝短发，风衣，透明伞 | `output/modelscope/qwen_1201_102851699_01.png` |
| 天台黄昏 | 黑发男生，校服 | `output/modelscope/qwen_1201_102923286_01.png` |

对比板：`output/modelscope/style_board_1201.png`

## 避坑

- 不写 `masterpiece, best quality, 8k, ultra detailed`：会拉向写实、成熟脸、塑料皮肤
- 不堆 `glowing particles` / `floating petals` / `light rays everywhere`：AI 味的主要来源
- `painterly` 单独用会滑向写实厚涂；必须和 `anime character illustration` 连用才锁得住二次元脸
- ~~Krea-2-Turbo 同 prompt 会出「动画背景美术」风，不适合本风格~~
  **这条是错的，已推翻** —— 见下面「Krea 2 才是二次元首选」。当时是把厚涂骨架
  （`Japanese commercial CG art` + `soft thick-paint rendering`）喂给了 Krea，把它带偏了。

## Krea 2 才是二次元首选（2026-12-01 实测推翻旧结论）

同一条简洁提示词（不带任何画风骨架）跑四个模型，1152×2048 seed 42：

| 模型 | 二次元质量 | 问题 |
| --- | --- | --- |
| **Krea 2** | **最好**：标准二次元五官、发丝细密有层次、背景樱花密集、色彩通透 | 无明显短板 |
| Qwen | 中等：脸偏成熟写实、背景空 | 二次元不是它强项 |
| H3 | 中等：五官对但边缘软糊、色彩发浑 | 缺线稿感 |
| Krea + retroanime LoRA + 触发词 | 90 年代复古赛璐璐风 | 风格限定，不适合现代插画 |

**结论：二次元用 `--model krea`，不要用 qwen / h3。**

关键提示词（越简洁越好，不要堆骨架）：

```
detailed anime character illustration, half-body shot of {人物}, {场景},
warm golden hour backlight, rim light on hair, vivid clean colors, shallow depth of field
```

### Krea 2 官方风格 LoRA（9 款全表，触发词已实测验证）

Krea 2 是通用基座（12B DiT），官方另发 **9 款风格 LoRA**，挂在 Turbo / Raw 上使用。
魔搭通道用 `--lora` 传模型 ID，**权重默认 1.0**：

```bash
--model krea --lora "krea/Krea-2-LoRA-retroanime" \
  --prompt "... , Purple retro anime style"
```

| LoRA | 触发词（实测有效） | 实际效果 |
| --- | --- | --- |
| `Krea-2-LoRA-retroanime` | `Purple retro anime style` | 90 年代赛璐璐：紫发蓝眼、线条清晰、平涂 |
| `Krea-2-LoRA-vintagetarot` | `vintage tarot style` | 复古塔罗牌：粗线、平涂、装饰框感、80 年代动画 |
| `Krea-2-LoRA-sunsetblur` | `ethereal motion blur style` | 运动模糊拖影，梦幻但脸会糊 |
| `Krea-2-LoRA-rainywindow` | `rainy window style` | **雨窗质感叠加**：水痕、颗粒，画风不变 |
| `Krea-2-LoRA-neondrip` | `Textured abstract style` | 粉紫霓虹、色彩浓烈、带纹理 |
| `Krea-2-LoRA-dotmatrix` | `Monochrome stippling style` | 单色点绘 |
| `Krea-2-LoRA-darkbrush` | `monochrome ink wash style` | 单色水墨 |
| `Krea-2-LoRA-kidsdrawing` | `naive expressive sketch style` | 儿童手绘 |
| `Krea-2-LoRA-softwatercolor` | `Art Deco watercolor style` | **装饰艺术**：几何纹样、彩色边框，不是普通水彩 |

**触发词必须写**，只挂 LoRA 不写触发词，效果会打折（实测第三格才出现明显的复古赛璐璐）。

**注意名字和效果对不上**：`sunsetblur` 实际是运动模糊（不是黄昏柔焦），
`softwatercolor` 实际是 Art Deco 装饰艺术（不是水彩），`neondrip` 触发词是
`Textured abstract style`。以触发词为准。

### 哪几款适合壁纸

实测七款同场景对比后：

- **`rainywindow` 是唯一「加质感但不换画风」的** —— 雨滴水痕叠在原画面上，
  二次元感保留完整，最适合做氛围壁纸
- `neondrip` 可做霓虹夜景题材，色彩浓但仍是二次元
- `retroanime` / `vintagetarot` / `softwatercolor` **风格过强**，会覆盖掉原本的精致画风，
  只适合特定复古题材
- `sunsetblur` 人脸会糊，不建议做人像壁纸
- **不挂 LoRA 的基准仍然是最好的通用选择**

### 社区为什么都在 ComfyUI 里跑

因为要同时挂三样东西，API 直调只能挂 LoRA：

1. **风格 LoRA**：9 款切换，每款配触发词
2. **放大插件**：Turbo 原生 2K，要 4K 壁纸得接 ESRGAN 类节点
3. **局部重绘 / ControlNet**：修手、修脸、控构图

魔搭 API 通道只支持 `loras` 字段，所以只能做「base + 单 LoRA」，
复杂工作流得回本地 ComfyUI。

对比板：`output/modelscope/board_anime_4way.png`、`board_krea_trigger.png`、
`board_krea_all_lora.png`

## 术语投放实验（2026-12-01，Qwen 同 seed 42 对照）

目的：验证「专业术语能不能提升画质」，以及投放多少才合适。
场景统一为「粉发少女樱花树下回头」，`--size 1024x1536 --seed 42`。

| 组 | 写法 | 结果 |
| --- | --- | --- |
| A | 朴素描述，无任何术语 | 构图完整、暖金夕阳，但人物偏小、背景偏空 |
| B | 堆 7 项术语（含 `cool blue shadows` + 前景虚化枝） | **退步**：整体压成冷蓝暗调，人物缩更小 |
| B2 | 只留 4 项（`85mm` / `f/1.8` / `golden hour backlight` / `rim light on hair`） | 人物饱满、逆光通透、发丝轮廓光明显 |
| C | A + `masterpiece, 8k, ultra detailed, best quality` | 与 A 几乎无差别，质量词无效 |
| D | 上面那条风格骨架 | 脸最精致，但色调偏灰、不通透 |
| E | B2 + `Japanese commercial CG illustration`（漏了 anime 锚定） | **翻车**：脸变写实成熟，二次元感丢失 |
| E2 | B2 + `detailed anime character illustration` + `half-body shot` | **最优**，二次元脸 + 逆光暖调 + 主体饱满 |

结论：

1. **术语有用，但 3~4 项是甜点区**。超过 5 项开始互相打架，`backlight` 撞 `cool blue shadows`
   会把整图压暗，`foreground branch out of focus` 会挤占主体。
2. **质量词确认无效**（A ≈ C）。`masterpiece/8k` 不提升也不破坏，纯占位。
3. **风格术语比技术术语更危险**。`Japanese commercial CG illustration` 单独出现会把 Qwen 拉向写实脸；
   必须 `detailed anime character illustration` 打头锚定。
4. **`half-body shot` 是构图开关**，比任何画质词都管用——不加人物必缩。

推荐组合（可直接复用）：

```
detailed anime character illustration, half-body shot of {人物}, {动作},
{场景}, 85mm lens, f/1.8 shallow depth of field,
warm golden hour backlight, rim light on hair strands
```

对比板：`output/modelscope/ab_test_terms_1201.png`、`output/modelscope/ab_test_final_1201.png`

## 光影词必须限定作用范围（2026-12-01 实测）

同一场景（粉发少女樱花树），Qwen 1152×2048 seed 42，只换光影描述。

| 组 | 光影描述 | 亮度 | 对比度 | 结果 |
| --- | --- | --- | --- | --- |
| P1 | 无 | 172.6 | 64.7 | 明亮柔和，干净 |
| P2 | `cinematic lighting, strong contrast, hard directional light, teal and orange grading` | **62.9** | 54.2 | 整图压成青绿暗调，过暗 |
| P3 | `dim moody lighting, low key, desaturated cool tones` | **37.6** | 35.1 | 几乎全黑，人物只剩轮廓 |
| P4 | `blue and red split lighting, neon rim light left blue right red` | 92.3 | 72.0 | **左蓝右红成功**，R=104 G=71 B=102 |
| P5 | `85mm, f/1.8, warm golden hour backlight, rim light on hair` | 132.7 | 58.3 | 明亮暖金，最通透 |

**核心问题：光影词是全局生效的。** 写 `dim moody lighting` 不是「调暗氛围」，
是把整张图连人一起压黑，亮度直接掉 135（172→37），完全不可用。

**解法：显式把主体排除在暗调之外。**

```
cinematic lighting, strong contrast, foreground branches framing the shot,
the girl is brightly lit and clearly visible, only the background is dark
```

加这一句后：亮度 62.9 → 85.6，对比度 54.2 → **75.5**，人物清晰、背景仍暗、层次更好。

同理，`low key` 也要配 `the girl is clearly lit with soft warm light,
background falls into deep shadow`（37.6 → 56.5）。

要点：

- **暗调类词（dim / low key / moody / cinematic）必须配主体亮度约束**，
  否则整图糊成一团黑
- **`blue and red split lighting` + 左右方向**能让 Qwen 准确出双色光，
  比 Civitai 的 `blue_and_red_light` LoRA 更准（那个 LoRA 没出红蓝光）
- 提示词控光**不会改变构图**，LoRA 会（前景树枝变粗、人物偏移）
- 但要克制数量，`cinematic + strong contrast + hard light + teal orange` 四项已经接近上限

## 厚涂质感：H3 明显优于 Qwen（2026-12-01 实测）

用户指出 Qwen 出的二次元「质感完全不行」。放大脸部后确认根因：

- **头发**是一缕缕碎发丝，没有厚涂的块面分层
- **鼻子嘴唇**有鼻梁结构、唇珠，写实处理
- **皮肤**均匀渐变，零笔触，3D 渲染感

加回厚涂骨架能改善（头发开始块面化、五官简化），但**Qwen 的天花板就在这里** ——
它能做到「精致平滑」，做不到「笔刷肌理」。

**换 H3（MiniMax/MiniMax-H3-Image）同提示词，一次到位**：

```
detailed anime character illustration, Japanese commercial CG art,
visible thick brush strokes, impasto oil paint texture,
flat-shaded anime face, glossy layered hair with distinct light bands,
half-body shot of {人物}, {场景}, white dress,
warm golden hour backlight, golden rim light on hair,
warm amber and gold color palette, shallow depth of field
```

实测对比（1152×2048）：

| 模型 | 头发 | 皮肤 | 笔触 | 结论 |
| --- | --- | --- | --- | --- |
| Qwen + 骨架 | 块面化但仍细密 | 光滑 | 无 | 精致但不像厚涂 |
| Qwen + 强化笔触词 | 块面 | 略简化 | 微弱 | 场景易跑偏（樱花树→远山） |
| **H3** | **大块面分层** | **有笔刷痕** | **明显** | **真正的厚涂** |

H3 要点：

- **必须显式写 `visible thick brush strokes, impasto oil paint texture`**，否则出平涂
- **默认偏粉紫**，要暖金必须写 `warm amber and gold color palette`（B 通道 166→146）
- **构图控制弱**：同 prompt 换 seed 7 会把人缩小、背景换成远山，**seed 42 更稳**
- 背景是色块堆叠，不是精细刻画 —— 要「每片花瓣独立」的密度还是得 GPT Image

对比板：`output/modelscope/board_style_faces_1201.png`、
`board_qwen_vs_h3.png`、`board_h3_warm_1201.png`

## 审美基准：什么叫「厚涂」（2026-12-01 用户纠正后重定）

**上面那节 H3 方案是错的，别再用。** 用户看到 `impasto oil paint texture` +
`visible thick brush strokes` 的成品直接说「画出来很难看」。

对照用户认可的两张图（`input/雪中星愿：蓝发少女的冬日微笑_4K_upscaled.png`、
`input/pixolet_raiden_fresh_4k.png`），真实标准是：

| 维度 | 用户要的 | 我错做成 |
| --- | --- | --- |
| 笔触 | **看不见笔触**，靠色彩层次塑形 | 粗油画笔刷痕 |
| 头发 | 一缕一缕**细密发丝 + 顺滑流向** | 大色块 + 硬白高光 |
| 高光 | 沿发丝的**细长柔光带** | 白色硬块（塑料感） |
| 色彩 | **干净分明**，每块颜色清透 | 粉黄褐混在一起，发浑 |
| 线稿 | **清晰轮廓**，赛璐璐感 | 笔触糊出来的软边 |
| 背景 | 建筑 / 灯笼 / 鸟居 / 远山等**具体道具** | 只有樱花枝和虚化 |

**「厚涂」在这里指日系商业插画的精致厚涂，不是油画 impasto。**
`impasto`、`visible brush strokes`、`oil paint texture` 一律不要写。

正确方向（赛璐璐 + 柔和渐变）：

```
detailed anime illustration, clean crisp lineart,
cel shading with soft gradient shadows,
sleek flowing hair with clear direction and long continuous highlight bands,
refined delicate skin,
half-body shot of {人物}, {场景}, white dress,
warm golden hour backlight, rim light on hair,
vivid clean colors, shallow depth of field
```

### 魔搭两个模型的天花板

同一条提示词跑 Qwen / H3，都比参考图差一截：

- **Qwen**：发丝够细，但脸偏成熟写实、头发偏褐、背景空
- **H3**：五官够二次元、发丝有流向，但头发仍偏毛躁、边缘软糊、色彩不够分明
- **两者共同短板**：背景缺少具体建筑道具，画面干净度和线稿感不足

这与 12-01 早先的结论一致：**Qwen 背景细节密度有硬上限，GPT Image 一次命中**。
魔搭这条路适合快速试构图和光位，出成品仍要回 GPT Image。

对比板：`output/modelscope/board_face_v2.png`、`board_face_v3.png`、
`board_full_v3.png`
