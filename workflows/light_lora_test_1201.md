# Civitai 光影 LoRA 实测（2026-12-01）

底模 `Counterfeit-V3.0_fix_fp16.safetensors`（SD1.5 动漫向），512×768，seed 42，
同一 prompt（粉发少女樱花树回头），只换 LoRA 与触发词。

测试脚本：`workflows/test_light_lora.py`
产物：`output/light_lora/`

## 结论速览

| LoRA | 权重 | 效果 | 判断 |
| --- | --- | --- | --- |
| Light 6 in 1 v3 | 0.8 | 与基线几乎无差别（亮度 186→190） | **无效** |
| Light 6 in 1 v3 | 1.5 | 六种触发词有明显区分 | 可用，但改构图 |
| Better Portrait Lighting | 0.8 | 真实侧逆光、皮肤光泽、景深 | **效果最强**，但脸偏写实 |
| Better light | 0.8 | **手部畸形、构图错乱** | 不兼容，别用 |

## Light 6 in 1（id 51300，v3=102044）

触发词与实测亮度（基线 186.6）：

| 触发词 | 亮度 | R | G | B | 表现 |
| --- | --- | --- | --- | --- | --- |
| `cinematic_light` | 159.6 | 190.6 | 150.3 | 137.9 | 压暗 + 前景树枝框景，对比最强 |
| `dim_light` | 157.6 | 189.9 | 145.1 | 137.6 | 最暗，背景转绿灰 |
| `soft_light` | 170.8 | 200.5 | 163.6 | 148.3 | 提亮 + 柔化，背景转绿 |
| `studio_light` | 172.3 | 200.3 | 163.8 | 152.7 | 饱和度最高，粉红浓 |
| `natural_light` | 173.6 | 203.7 | 168.3 | 148.9 | 最亮最均匀 |
| `blue_and_red_light` | 175.0 | 206.8 | 158.6 | 159.6 | B 通道最高，但**没出典型红蓝霓虹光** |

**关键：权重 0.8 时基本无效，必须 1.2~1.5。** 代价是构图被改变——前景树枝变粗变多、
花瓣数量增加、人物位置偏移。它是「整体氛围重塑」型，不是「精确控光」型。

## Better Portrait Lighting（id 41809，ver 53221）

触发词 `Dramatic lighting`，权重 0.8 即生效（亮度 186.6→162.5）。

效果是真实的侧逆光 + 皮肤高光 + 景深层次，光影质感明显优于另外两个。
但会把二次元脸拉向写实成熟，且人物占画面比例变小。适合写实向壁纸，不适合纯二次元。

## Better light（id 33589，ver 39885）

无触发词，权重 0.8 直接崩：手部畸形、人物姿态怪异、构图混乱。
在 Counterfeit 这类动漫底模上不兼容，不建议使用。

## 另外两个看过但没测的

- **Better Light & Shadow**（id 3039481）：有 **Krea 2** 和 **MOSS Image** 版本，
  但魔搭 API 的 `loras` 参数只认魔搭平台自己的模型 ID，挂不了 Civitai 权重；本地也没有这两个底模。
- **Yu_Glass Light Transmission**（id 692031）：玻璃/透光材质增强（`translucent`、
  `Glass Curtain Wall Structure`），不是光影氛围，跳过。

## 用法建议

- 想要氛围变化（压暗 / 转调 / 加框景）：`Light 6 in 1` @1.2~1.5
- 想要真实光影质感、可以接受写实化：`Better Portrait Lighting` @0.8
- 纯二次元壁纸：**不建议挂这些 LoRA**，用提示词的
  `warm golden hour backlight` + `rim light on hair strands` 更可控（见 `prompt_style_anime_cg.md`）
