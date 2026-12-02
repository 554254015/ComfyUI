# 魔搭 Krea2 LoRA 出图 · 风格配方库

出图风格的可执行配方。**每条配方都能用一条命令复现**，同 seed 同参数结果字节一致。

## 三份文档的分工

| 文件 | 职责 | 什么时候读 |
| --- | --- | --- |
| 本文 | 风格配方（prompt 原文 + 参数 + 实测指标） | 要出图、要复现某个风格、要加新风格 |
| `docs/modelscope-api-image-models.md` | 模型能力与官方参数差异 | 换模型、查 size/限流/参数边界 |
| `CLAUDE.md` 魔搭一节 | 踩坑记录与关键结论索引 | 排查问题 |

可执行部分不在本文——prompt 已固化在 `workflows/modelscope_draw.py` 的 `PROMPTS` 字典里。
**本文是设计依据和查阅表，脚本是执行体，两边要同步改。**

## 通用铁律

1. **`--style ""` 不能省**。脚本默认会拼「原神」风格词，一拼就跑偏。
2. **`--lora-weight` 必须显式写**。脚本默认 `1.0/n`，单 LoRA 就是 1.0，出图会明显发闷。
3. **权重是亮度主控项，不是 prompt**：

   | LoRA 权重 | 亮度 | 说明 |
   | --- | --- | --- |
   | 0.65 | 135.4 | 通透，但厚涂层次丢一半 |
   | **0.8** | **123.2** | 甜点，层次与通透平衡 |
   | 1.0 | 114.6 | 发闷，头发也夸张过头 |

   每加 0.15 权重掉 12 个亮度。
4. **提亮词大多无效**。`bright airy exposure / luminous skin / sunlit highlights` 只 +1.1，
   等于没写。只有 `soft high key lighting` 涨 +5.4。要提亮先降权重，再加这一句。
5. **API 指定不了训练档位**。传 `model_id/xxx-st3000.safetensors` 和只传 `model_id`
   返回 MD5 完全相同，服务端只认 model_id 走默认档。要 st1000~9000 其他档只能本地 diffsynth。
6. **触发词 `dygdm` 可省**（加与不加 MAE 9.99，对比无 LoRA 的 47.69）。
7. **色相随 seed 波动**。同 prompt 三个 seed 实测 74.7 / 75.2 / 82.1，定稿前至少看 3 个 seed。

## 配方索引

| 代号 | 风格 | 底座 + LoRA | 权重 | 尺寸 | 出图 |
| --- | --- | --- | --- | --- | --- |
| **n4** | 海边少女 · 厚涂光影 | krea + `dmgy_krea2_trubo` | 0.8 | 1152×2048 | `docs/samples/style_n4_seed77002.png` |
| **n4cg** | 海边少女 · 3D CG 渲染 | 同上 + 中文 CG 锚点 | 0.8 | 1152×2048 | 见下方对比 |
| **n5** | 星光少女 · 深暖色侧逆光 | krea + Ink / 原神立绘 / teal-gold 三件套 | 各 0.35 | 1152×2048 | `docs/samples/style_n5_seed12345.png` |

---

## n4 · 海边少女厚涂光影（2026-12-01 定稿）

**适用场景**：动漫女性手机壁纸源图，需要厚涂光感、皮肤通透、发丝体积感。
偏「傍晚转白天」的柔和户外光，不是强逆光也不是平光。

**命令**：

```bash
python workflows/modelscope_draw.py --model krea --style "" --preset n4 \
  --lora zhneshushu/dmgy_krea2_trubo --lora-weight 0.8 \
  --size 1152x2048 --seed 77002
```

**Prompt 原文**：

```
masterpiece, best quality, 1girl, solo, upper body, looking at viewer,
delicate facial features, detailed eyes, long dark brown wavy hair, loose bangs,
windblown hair strands, faded apricot linen shirt, white camisole,
light blue denim jeans, seaside, bright sky, distant hills, cinematic lighting,
floating dust motes, soft high key lighting, even bright illumination
```

**参数与实测**：

| 项 | 值 |
| --- | --- |
| 底模 | `krea/Krea-2-Turbo` |
| LoRA | `zhneshushu/dmgy_krea2_trubo`（动漫光影） |
| LoRA 权重 | 0.8 |
| 尺寸 | 1152×2048（9:16） |
| 参考 seed | 77002 |
| 亮度 / 饱和 / 对比 / 线条 | 128.6 / 0.298 / 56.7 / 5.63 |
| 耗时 | 约 39s |
| 复现 MD5 | `4e0f2da570274a06` |

**prompt 里每一项的作用**（改配方时别乱删）：

| 片段 | 作用 |
| --- | --- |
| `faded apricot linen shirt, white camisole, light blue denim jeans` | **压橙色饱和的关键**。写 `orange shirt` 会爆到 0.331，换 `faded / washed out` 才落到 0.218~0.298 |
| `soft high key lighting, even bright illumination` | 唯一有效的提亮词组（+5.4） |
| `floating dust motes` | 空气粒子，出「照片感」的关键细节 |
| `windblown hair strands` | 发丝体积。写 `messy hair` 会吹成一团旗子 |
| `delicate facial features, detailed eyes` | 保住二次元五官。缺了脸就往真人跑 |
| `masterpiece, best quality` | 提细节密度，但同时会抬高对比，跟低饱和需求打架，取舍看具体出图 |

**已知局限**：背景虚化只做到远山朦胧，海面仍清晰；肤质是厚涂级别，到不了照片级。
这两项纯文生图补不了，要上 `--ref`。

---

## n4cg · 海边少女 3D CG 渲染（2026-12-01）

n4 末尾追加一个**中文画风锚点**。这是画风层面的质变，不是细节微调：
厚涂笔触消失，皮肤变成亚光渲染质感，亚麻经纬、牛仔水洗、发丝分束都显出来了。

**命令**（与 n4 唯一差别是 `--preset n4cg`）：

```bash
python workflows/modelscope_draw.py --model krea --style "" --preset n4cg \
  --lora zhneshushu/dmgy_krea2_trubo --lora-weight 0.8 \
  --size 1152x2048 --seed 77002
```

**追加的锚点**（接在 n4 的 prompt 末尾）：

```
电影级日系半写实3D CG 动画静止帧 半写实风格化CG角色
```

| 项 | 值 |
| --- | --- |
| 亮度 / 饱和 / 对比 / 线条 | 128.6 / 0.280 / 56.3 / 4.19 |
| 纹理 Lap（单 seed 77002） | 57.18，基线 71.24 |
| 纹理 Lap（4 seed 均值） | **62.3**，基线 71.24，**降 12.5%** |
| 复现 MD5 | `aa4b7484a559` |

**中文 vs 英文 vs 位置**（同 seed 77002）：

| 变体 | 线条 | 饱和 | 纹理 Lap |
| --- | --- | --- | --- |
| 不加（n4 基线） | 4.52 | 0.298 | 71.24 |
| 中文·句尾 | 4.19 | 0.280 | 57.18 |
| 英文·句尾 | 4.24 | 0.283 | 61.82 |
| 中文·句首 | 4.26 | 0.272 | **53.29** |
| 英文·句首 | 4.17 | 0.277 | 56.72 |

四条结论：
1. **中文确实生效**，不是被忽略——krea 的文本编码器是 `Qwen/Qwen3-VL-4B-Instruct`，中文原生支持。
2. **中文比英文推得更狠**（句尾 57.18 vs 61.82，句首 53.29 vs 56.72）。要更强的 CG 感用中文，
   要保留更多纹理用英文。
3. **放句首更狠，但会挤压环境信息**——构图会往近景走，损失场景。
   **要保留远景就用句尾**，这也是 n4cg 的选择。
4. **纹理降 12.5% 不等于变糊**：线条同步降了（4.52→4.19），是笔触噪点换成干净渲染。
   如果反而喜欢更"糙"的手绘笔触感，就别加这个锚点，回到 n4。

**单 seed 会骗人**：seed 77002 跑出 57.18，另外三个 seed 是 64.90 / 63.00 / 64.18。
定论要取多 seed 均值，单张不能作数。

---

## n5 · 知更鸟（Robin）· 深暖色侧逆光（2026-12-02 定稿）

**角色**：崩坏：星穹铁道 · 知更鸟（Robin）。参考图固化在 `workflows/refs/robin/`。

**适用场景**：已有角色参考图，需要**锁脸 + 去 AI 味 + 电影感侧逆光**的动漫头像 / 壁纸源图。
必须有 `--ref`，纯文生图不锁脸。

**命令**：

```bash
python workflows/modelscope_draw.py --model krea --style "" --preset n5 \
  --ref "workflows/refs/robin/ref_smile_full.png,workflows/refs/robin/face_smile.png,workflows/refs/robin/face_neutral.png" \
  --negative "sparkles, glitter, floating particles, fireflies, glowing dots, dust, bokeh, bloom, lens flare, flat lighting, plastic skin, airbrushed, rainbow eyes, red eyeliner, overexposed, 3d render, cgi, chibi, oversized eyes, round face, adult woman" \
  --lora "Q491791643/Krea-2-Turbo_Ink_Genshin_Style_Mugi_v1.0,Q491791643/Krea-2-Turbo_Style_Genshin_AnimeIllust_Mugi_v1.1,ilkerzgi/krea-2-teal-gold-raking-light-lora" \
  --lora-weight 0.35 --size 1152x2048 --seed 12345
```

**Prompt 原文**（已固化在 `PROMPTS["n5"]`）：

```
same character as the reference images, identical face, 1girl, teenage girl, 17 years old,
youthful face, slim cheeks, gentle closed-mouth smile, looking at viewer,
pale lavender periwinkle hair, layered medium-length wavy hair, side-swept bangs,
small white star hair clip, large white feathered wing hair ornaments on both sides of head,
thin gold halo ring behind head, almond-shaped eyes, teal green irises,
four-pointed star-shaped pupils, soft gold eyeliner, small pink star mark under eye,
slim face, slender neck, blue and purple ornate dress with gold star-shaped collar,
pearl necklace, warm golden rim light from the right, dark warm brown background,
soft directional lighting, gentle shadow on the left side of her face, matte skin,
subtle skin shading, painterly anime illustration, crisp clean lineart, cel shading,
muted natural colors, cinematic lighting
```

**负向词**：

```
sparkles, glitter, floating particles, fireflies, glowing dots, dust, bokeh, bloom,
lens flare, flat lighting, plastic skin, airbrushed, rainbow eyes, red eyeliner,
overexposed, 3d render, cgi, chibi, oversized eyes, round face, adult woman
```

**参数与实测**：

| 项 | 值 |
| --- | --- |
| 底模 | `krea/Krea-2-Turbo` |
| LoRA | Ink（锁脸）+ 原神立绘（画风）+ teal-gold（青金侧光） |
| LoRA 权重 | 各 0.35（脚本对多 LoRA 等权） |
| 参考图 | 微笑全身图 + 微笑脸部裁切 + 中性脸部裁切，3 张 |
| 尺寸 | 1152×2048（9:16） |
| 参考 seed | 12345 |
| 复现 MD5 | `0d570d7457d20d0f2cbe6875359557cc` |
| 样例 | `docs/samples/style_n5_seed12345.png` |

**prompt 里每一项的作用**（改配方时别乱删）：

| 片段 | 作用 |
| --- | --- |
| `warm golden rim light from the right, dark warm brown background` | **去 AI 味的关键**：单向轮廓光 + 暗部，替代亮紫 bokeh 的均匀平光 |
| `teal green irises, soft gold eyeliner` | 去掉彩虹渐变瞳和亮红眼线——这两个是最重的 AI 痕迹 |
| `matte skin, subtle skin shading` | 压塑料高光 |
| `Ink 0.35 + 原神立绘 0.35 + teal-gold 0.35` | Ink 锁脸、原神补画风、teal-gold 出青金侧光；三者等权是甜点 |
| 负向 `bloom / sparkles / bokeh / dust` | 光斑和粒子是 AI 味主要来源，必须进负向 |
| `1girl, teenage girl, 17 years old` | 年龄锚点。写 `1woman / mature` 会变熟女，只写 `1girl` 不写年龄会幼态 |
| `large white feathered wing hair ornaments on both sides of head` | 头部羽翼发饰，缺了就不像参考角色 |
| `same character as the reference images, identical face` | 与 `--ref` 配合锁人；参考图必须是同一角色的清晰面部 |

**已知局限**：

- 必须有角色参考图；纯文生图不锁脸，跑出来只是「同风格路人」。
- **服务端偶发漂移**：同 seed 同参数连续两次复现，一次与样例 MD5 完全一致
  （`0d570d…`），另一次视觉接近但 MD5 不同（像素均差 8.5）。定稿前建议连跑两次比对。
- 三个 LoRA 等权，脚本不支持单独调某一个；要改光影强度只能整体调权重。
- 换装只改服装段，**别动光照与眼妆段**，否则 AI 味会立刻回来。

## LoRA 选型对照

同 prompt、同 seed（77002）、1152×2048 下横向实测，线条强度 = Sobel 梯度均值，约等于二次元程度。

| 取向 | LoRA | 线条 | 亮度 | 饱和 | 判断 |
| --- | --- | --- | --- | --- | --- |
| **厚涂光影** | `zhneshushu/dmgy_krea2_trubo` | 5.75 | 123.2 | **0.308** | 饱和最高、亮度最低，靠堆颜料不靠线条（n4 用它） |
| **纯二次元线条** | `Liudef/XB_KREA_2_TURBO_ECY_V2` | **6.63** | 156.4 | 0.265 | 线条最清晰、无瑕疵，五官结构最稳，**适合做动态壁纸源图** |
| 二次元+光影 | 上面两者各 0.5 | 5.67 | 145.8 | 0.261 | 兼顾，静态氛围图用 |
| 硬赛璐璐 | `Q491791643/...Fantasy_Anime_Mugi_v1.1` | **8.71** | 162.4 | 0.258 | 线条最硬，最像漫画，光感偏平 |
| 原神立绘 | `Q491791643/...Genshin_AnimeIllust_Mugi_v1.1` | 5.90 | 151.0 | 0.229 | 高饱和强光斑，手部易崩 |
| 半写实写真 | `orangeHong/allin-suiyuan1-krea2-turbo` | — | 146.7 | 0.160 | 最贴小红书写实风，但偏真人 |
| 半写实柔光 | `Q491791643/...SoftGlow_SemiRealPortrait_Mugi_v1.0` | — | 142.6 | 0.160 | 脸部最精致，色相偏冷（105.5） |
| **别用** | `Liudef/XB_KREA_2_TURBO_CG` | **4.73** | **111.4** | 0.223 | 又暗又糊，双重扣分 |

**搜 LoRA**：`PUT https://www.modelscope.cn/api/v1/dolphin/models`，
body `{"PageSize":40,"PageNumber":1,"Name":"<关键字>","SortBy":"Default"}`。
按 `BaseModel` 含 `krea/Krea-2-Turbo` + `AigcType=LoRA` 过滤，目前 96 个。不用开浏览器。

## 调参方法论

**压过饱和的颜色：换词不换色。** 直接写颜色名必然爆饱和，加材质和褪色修饰才压得住。

| 想压 | 别写 | 改写成 |
| --- | --- | --- |
| 橙 | `orange shirt`（饱和 0.331） | `faded apricot linen shirt, washed out pale orange fabric`（0.218） |
| 整体 | `highly detailed, masterpiece` | 减掉或降低词频，它们同时抬高对比 |

**调对比度靠降权重，不靠词。** `low contrast` / `very low contrast` 实测对对比度
几乎零影响（56.2 vs 55.8），画面该硬还是硬。

**测改动要控变量。** 服务端同 seed 同参数结果是确定的（MD5 一致），
所以 A/B 只改一个变量、固定 seed，结论才立得住。

## 加新风格的流程

1. 先跑候选，同 seed 出 3~5 张，用亮度/饱和/对比/线条四项指标量化筛
2. 定权重：从 0.8 起，暗了降、层次不够升，每次 0.15 一档
3. 定稿后：`PROMPTS` 加 key → 复制样例到 `docs/samples/` → 本文补一条配方卡 → 
   用新命令跑一次比对 MD5，确认可复现
4. `CLAUDE.md` 只在结论有变化时改，不逐条堆配方
