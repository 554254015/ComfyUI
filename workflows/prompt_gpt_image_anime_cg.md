# GPT Image 用：二次元厚涂 CG 提示词

目标画风：日系商业 CG 厚涂插画（参考图 = 书店粉发少女）。
关键不是堆「精致」形容词，而是写死四件事：**硬光投影 / 书脊独立 / 发丝分缕 / 胶片颗粒**。

---

## 精简版（推荐 —— GPT 喂长提示词会过度理解）

GPT Image 对细节约束会逐条执行甚至放大：写「远景有雾」就全画面加雾，
写「前景框景」就塞一堆前景杂物。**提示词只该描述画风，场景一句带过。**

标准版（约 100 字）：

```
日系商业 CG 厚涂插画。一位粉色长发的少女站在二手书店的书架旁，低头看书。

画风：柔和的厚涂笔触，二次元精致脸，强逆光，明暗对比硬，色彩鲜艳通透——受光处暖金、暗部青蓝。发丝分缕接轮廓光，书脊细节清晰，轻微的胶片颗粒。
```

极简版（约 50 字）：

```
日系商业 CG 厚涂插画，一位粉发少女在二手书店书架旁低头看书。强逆光，硬对比，色彩鲜艳通透，厚涂笔触，二次元精致脸，发丝分缕有轮廓光。
```

换场景只改第一句主体，画风段原样不动。

---

## 长版中文提示词（细节多，GPT 易过度理解，谨慎用）

```
一张日系商业 CG 风格的厚涂动漫插画，横向 16:9 构图。

一位粉色长发的少女站在二手书店的高大木书架旁，低头看着手里的书，视线落在书页上。她戴一枚小发夹，穿藏青色马甲（胸前有一枚白色星星徽章）、白衬衫和百褶裙。

光线是这张画最重要的部分：低角度的午后阳光从右侧窗户斜射进来，在书架和木地板上切出锐利的窗框阴影。阳光直接照到的地方高光轻微过曝，阴影部分保持冷蓝色调而不是灰色。空气里有稀薄的浮尘，只在光柱中隐约可见。

背景的信息量极大：书架上的每一本书都是独立的物体，有各自的厚度、颜色和书脊文字，堆放得不整齐，有些互相斜靠。窗台上摆着绿植和一束白花，玻璃外面能看到安静的街道和建筑。

画面前景有虚化的书架边缘作为框景，形成浅景深。

渲染方式：柔和的厚涂笔触，皮肤和布料有细腻的手绘明暗过渡，发丝一缕一缕地接住轮廓光，带轻微的 35mm 胶片颗粒，色彩干净通透——受光处暖金，暗部冷蓝。

人物的脸是标准的二次元动漫脸：大眼睛、小鼻子小嘴、虹膜平涂带锐利高光，不是写实人脸。
```

中文版要点：所有「不要」都改成了正面表述（「阴影保持冷蓝」而不是「不要灰」），
因为 GPT Image 对负面词有概率反向理解。只有最后一句「不是写实人脸」保留否定，那是必须的。

---

## 英文版主提示词（中文版效果不稳时换这个）

首行括号里按需选比例：横屏 `wide 16:9 horizontal composition`，
竖屏壁纸 `tall 9:16 vertical composition`。

```
A painterly anime illustration in the style of a high-end Japanese commercial CG artwork, (wide 16:9 horizontal composition).

A girl with voluminous long pink hair and a small hair clip stands at a tall wooden bookshelf in a second-hand bookstore, looking down at the open book in her hands. She is not facing the camera. She wears a navy vest with a white star emblem over a white shirt and a pleated skirt.

Lighting is the most important part. Hard, low afternoon sunlight rakes in from a window on the right, casting sharp window-frame shadows across the shelves and the wooden floor. Highlights blow out slightly where the sun hits. Shadows stay cool and blue rather than gray. Dust is faintly visible in the light, but sparse — not a shower of glowing particles.

The background is extremely dense with detail: every book on the shelf is a distinct object with its own thickness, color, and spine lettering, stacked unevenly, some leaning against each other. Potted plants and a vase of white flowers sit on the windowsill, and a quiet street with buildings is visible through the glass.

The extreme foreground has a blurred edge of a bookshelf framing the shot, giving a shallow depth of field.

Rendering: soft thick-paint brushwork, delicate shading on skin and fabric, individual wispy strands of hair catching the rim light, subtle 35mm film grain, clean vivid colors — warm gold in the light, cool blue in the shadow.

Avoid: smooth plastic skin, uniform soft studio lighting, flat cel shading, a clean or empty background, a shower of bokeh particles, the character staring straight at the camera, generic "AI art" gloss.
```

---

## 换场景 / 换人物

只改第 2、3 段（人物 + 场景），第 1、4、5、6 段原样保留。这是风格锁。

替换示例（中文）：

**雨夜便利店**
```
一位银蓝色短发的少女站在雨夜便利店门口，撑着一把透明伞，视线望向侧边。她穿米色风衣。

光线：门口一盏冷白荧光灯管，店里的暖光从身后窗子溢出，湿漉漉的柏油路面有硬反光，夜色阴影呈深蓝色，雨丝被光照亮。
```

**天台黄昏**
```
一位黑发凌乱的少年穿着校服靠在天台栏杆上，领带被风吹起，视线望向城市远处。

光线：低角度的夕阳在他正后方，头发和肩膀边缘烧出强烈的轮廓光，水泥地上拉出长长的影子。
```

替换示例（英文）：

**雨夜便利店**
```
A girl with short silver-blue hair in a beige trench coat stands at the entrance of a small convenience store on a rainy night, holding a transparent umbrella. She is looking off to the side, not at the camera.

Lighting: a single cold fluorescent tube over the door and warm light spilling from the shop window behind her, hard reflections on the wet pavement, deep blue night shadows. Rain streaks catch the light.
```

**天台黄昏**
```
A boy with messy dark hair in a school uniform leans on the railing of a rooftop, wind lifting his loose tie. He is looking at the city, not at the camera.

Lighting: hard low sun directly behind him, strong rim light burning along his hair and shoulders, long shadows across the concrete.
```

---

## 效果不对时拧这几个旋钮

表里是补进 prompt 的短句，用英文更稳（模型对英文视觉术语响应更准），直接追加即可。

| 症状 | 加这句 |
| --- | --- |
| 脸偏写实、偏成熟 | 开头加 `Clear 2D anime face: large eyes, small nose and mouth, flat-shaded iris with sharp highlight` |
| 光线还是太软太平 | 第 3 段开头加 `Hard light only — no diffusion, no softbox. Shadow edges are razor sharp.` |
| 背景还是糊成一片 | 第 4 段加 `Individual book titles are readable. Wood grain and metal brackets are visible on the shelf frame.` |
| 太干净、像渲染图 | 第 6 段加 `Visible paint texture and uneven brush edges, slight chromatic fringing at high-contrast edges.` |

---

## 两个不要

- **不要**写 `masterpiece, best quality, 8k, ultra detailed`：GPT Image 会理解成「拍得更清楚」，直接拉向写实摄影感
- **不要**写 `glowing particles / floating petals / light rays everywhere`：这是「AI 味」的主要来源，参考图里的尘粒是稀薄克制的

---

## 已验证结果（2026-12-01）

GPT Image 用中文版一次出图即命中，对比板 `output/modelscope/ref_vs_gpt_1201.png`。
命中的四个点，正是加进去的那几句：书脊独立带文字、窗框投影、前景虚化书架框景、发丝分缕。

**但与参考图仍有三个气质差异**（同一张图对比得出）：

| 项 | 参考图 | GPT 出图 |
| --- | --- | --- |
| 光位 | 强逆光，人物背光，脸在阴影里只有轮廓光 | 侧光，正面受光，脸明亮 |
| 光斑 | 斑驳——树叶和窗格影子不规则散落 | 规整的窗格投影块 |
| 空气 | 远景过曝发白、有雾感 | 全画面清晰锐利 |
| 色调 | 暖旧棕金 + 青蓝阴影 | 冷清蓝紫 + 粉 |

## 逆光电影感变体（要贴参考图气质时用）

已把整段拼好，直接复制即可，不用自己替换段落。

```
一张日系商业 CG 风格的厚涂动漫插画，横向 16:9 构图。

一位粉色长发的少女站在二手书店的高大木书架旁，低头看着手里的书，视线落在书页上。她戴一枚小发夹，穿藏青色马甲（胸前有一枚白色星星徽章）、白衬衫和百褶裙。

光线：强烈的逆光，明暗对比很硬。人物背后的窗户过曝发白，阳光从她身后打来，只在她头发和肩膀边缘烧出一圈轮廓光，正脸落在阴影里，但仍能看清五官。光斑是斑驳的——树叶和窗格的影子不规则地散落在书架和地板上，投下明亮的亮块，亮块边缘清晰、亮度很高。只有最远处的街道有一点薄雾，近景的书架和人物保持清晰通透、对比强烈。

背景的信息量极大：书架上的每一本书都是独立的物体，有各自的厚度、颜色和书脊文字，堆放得不整齐，有些互相斜靠。窗台上摆着绿植和一束白花，玻璃外面能看到安静的街道和建筑。

画面前景有虚化的书架边缘作为框景，形成浅景深。

渲染方式：柔和的厚涂笔触，无线厚涂，边缘靠色块和明暗过渡，不要深色描边线稿。皮肤和布料有细腻的手绘明暗过渡，发丝一缕一缕地接住轮廓光，带轻微的 35mm 胶片颗粒。色彩鲜艳饱和、通透干净：受光处是明亮的暖金，暗部是压得深的青蓝，暗部要深、高光要亮，明暗层次拉开。

人物的脸是标准的二次元动漫脸：大眼睛、小鼻子小嘴、虹膜平涂带锐利高光，不是写实人脸。
```

英文完整版：

```
A painterly anime illustration in the style of a high-end Japanese commercial CG artwork, wide 16:9 horizontal composition.

A girl with voluminous long pink hair and a small hair clip stands at a tall wooden bookshelf in a second-hand bookstore, looking down at the open book in her hands. She is not facing the camera. She wears a navy vest with a white star emblem over a white shirt and a pleated skirt.

Lighting: strong backlight with hard contrast. The window behind her blows out to white, sunlight comes from behind, burning a bright rim light along her hair and shoulders while her face stays mostly in shadow but still readable. The light is dappled — irregular leaf and window-frame shadows scatter across the shelves and floor, casting bright patches with crisp edges and high brightness. Only the far street has a faint haze; the shelves and the figure stay sharp and clear.

The background is extremely dense with detail: every book on the shelf is a distinct object with its own thickness, color, and spine lettering, stacked unevenly, some leaning against each other. Potted plants and a vase of white flowers sit on the windowsill, and a quiet street with buildings is visible through the glass.

The extreme foreground has a blurred edge of a bookshelf framing the shot, giving a shallow depth of field.

Rendering: soft thick-paint brushwork with no dark outline — edges are defined by color blocks and value transitions, not lineart. Delicate hand-painted shading on skin and fabric, individual wispy strands of hair catching the rim light, subtle 35mm film grain. Vivid saturated transparent colors: sunlit areas in bright warm gold, shadows in deep teal-blue, deep darks and bright highlights, strong tonal separation.

The face is a clear 2D anime face: large eyes, small nose and mouth, flat-shaded iris with a sharp highlight. Not a realistic human face.
```

## 做系列图时的一致性

GPT Image 在同一会话内会继承前面的风格，**换新会话风格会漂**。两个办法：

1. 同一会话连续出图，只换第 2、3 段
2. 换会话时，把第 1、4、5、6 段**逐字复制**，一个字都不要改写——改写一个形容词，风格锚点就松了

