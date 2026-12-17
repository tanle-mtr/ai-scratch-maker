# 星屑敲敲乐 · 素材清单与生图提示词

> 由 `new_project.py --genre whack --name 星屑敲敲乐` 生成。
> **这一步不是可选的**：模板 IR 里的素材是占位/示例，直接交付就是「画面糙」的旧样子。
> 逐项用 ImageGen 生成后经 `prep_asset.py` 整理，再写回 IR 的 `asset:`。

## 必须替换的位图（门禁 D 层会查）

规格表要求至少 **3 个被真正引用的位图造型**。
「被引用」指写进 costumes/backdrops 且被 project.json 记录，孤儿素材不算。

| 用途 | 提示词要点 |
|---|---|
| 游戏主场景背景（含地洞排布） | 主视觉，横版 4:3，暖色儿童绘本风，中央留活动区，无文字 |
| 锤子 / 指针（点击工具） | 透明背景 PNG，圆润带描边，高度≤舞台 1/3，四方向可辨识，无文字 |
| 冒头的目标物 | 透明背景 PNG，同上画风，轮廓与主角明显区分，无文字 |
| 首页背景 | 与 游戏主场景背景（含地洞排布） 同场景，中央大面积留白给标题，无文字 |
| 开始按钮 | 圆角窗口 + 五层体积感，单独 PNG，无文字（文案用角色） |
| 结算页 | 与首页同系列，留出「再来一局 / 返回」按钮位置，无文字 |

### 统一画风约束（每张图都要遵守）

- **风格统一**：同一作品所有素材用同一种画风（儿童绘本厚涂 / 柔和水彩 / 扁平矢量三选一），
  暖色为主、柔和光照、圆润造型，避免写实照片与卡通混搭。
- **禁用配色**：冷灰（B 明显 > R 且 R≈G）、深绿 `#216E09` / 深蓝绿 `#2F7365` 做填充。
  取 §198 的 18 色 HEX 色板；颜色字面量一律 6 位 `#rrggbb`。
- **画面里不要任何文字**：Scratch 造型里写字会因字体缺失/缩放糊掉（铁律17）。
  标题、分数、按钮文案一律由独立角色或 UI 面板承担。
- **背景**：横版 4:3，主体留中央安全区，四周留出 UI 与角色活动空间，不要填满细节。
- **角色**：透明背景 PNG，角色高度约为舞台的 1/3，轮廓清晰、带描边，方便做挤压拉伸。
- **按钮/面板**：窗口圆角 + 五层体积感（投影→外描边→渐变→顶高光→底内阴），
  Scratch 无九宫格，面板请按目标尺寸直接出图。
- 生成后一律走 `scripts/prep_asset.py` 整理尺寸，再写回 IR 的 `asset:`。

## 模板 IR 当前引用的素材

- 位图 7 个、矢量 5 个、音频 8 个、社区素材 0 个。

```
  assets/whack_a_mole/title_bg.png
  assets/whack_a_mole/btn_start.png
  游戏场景
  assets/whack_a_mole/ground.svg
  assets/audio/bgm_calm.wav
  assets/audio/fx_hit.wav
  assets/audio/fx_coin.wav
  assets/audio/fx_pop.wav
  assets/audio/ev_levelup.wav
  assets/audio/ev_win.wav
  assets/audio/ev_lose.wav
  assets/audio/ui_click.wav
  {
  首页
  assets/whack_a_mole/mole_up.svg
  assets/whack_a_mole/mole_hit.svg
  assets/whack_a_mole/hammer.svg
  assets/whack_a_mole/spark.svg
  assets/whack_a_mole/levelup.png
  assets/whack_a_mole/settlement.png
  assets/whack_a_mole/btn_restart.png
  assets/whack_a_mole/btn_home.png
  assets/whack_a_mole/byline.png
```

## 音效（四层响度，铁律18）

ui 点击 ≤0.25s / fx 反馈 -9dBFS / ev 胜负 -3dBFS / amb 背景 -15dBFS；
首尾归零、DC<0.01、UI 音禁用「播放声音直到结束」。
可直接复用 `scripts/gen_sfx_kit.py` 的 22 个预设，但**至少替换 1~2 个为主题专属音**。

## 替换后的验收命令

```bash
python scripts/build_sb3.py --ir examples/star_whack.yaml --out examples/output/star_whack.sb3 --workdir <临时目录>
python scripts/quality_gate.py --sb3 examples/output/star_whack.sb3 --spec examples/star_whack.quality.json --strict
bash scripts/verify_project.sh --only-advisory   # 秒级看性能/可访问性建议
```

> 交付前还要逐条过 `references/self-review.md` 的 9 类软性自查，
> 以及 `scripts/verify_project.sh` 全量回归。

---

## ✅ 已替换：星屑主题素材（v0.28.0）

全部新素材在 `examples/assets/star_whack/`（共 23 个），ImageGen 2K 出图 + `prep_asset.py` 整理：

| 文件 | 用途 | 来源 |
|---|---|---|
| `game_bg.png` (480x360) | 游戏主背景（星空草地 + 3x3 九洞） | ImageGen 2K 4:3 |
| `title_bg.png` (480x360) | 标题页背景（无文字） | ImageGen 2K 4:3 |
| `star_up.png` (130x130) | 星灵冒头造型 | ImageGen 2K → remove-bg + trim |
| `star_hit.png` (130x122) | 星灵受击造型（XX眼+转圈星） | ImageGen（以 star_up 为参考图 edit） |
| `wand.png` (60x120) | 星杖（替换锤子） | ImageGen 2K → remove-bg + trim |
| `spark.svg` | 命中原点四角火星 | 手写 SVG（渐变+光晕） |
| `title_text.png` | 「星屑敲敲乐」标题字角色 | PIL 渲染（不烤进背景图 · 铁律17） |
| `btn_start/restart/home.png` | 三枚圆角按钮（五层体积感） | PIL 绘制（渐变+描边+高光+投影） |
| `settlement.png` | 结算面板（带「时间到！/看看你敲了几只」） | PIL 绘制 |
| `levelup.png` | 「升级！」飘字 | PIL 绘制 |
| `byline.png` | 署名（CC BY-SA） | PIL 绘制 |
| `d0..d9.png` | 亮色数字字形（39x56） | PIL 渲染（深色背景可读） |

**洞位对齐**：9 个洞的坐标按生成背景实测调整 → 洞x `-100/0/100`，洞y `-20/-68/-115`
（原骨架 3x3 网格 -150/0/150、70/-10/-90）；星灵 `size` 85→**60**（行距仅 48px，85% 会重叠）。

**验收**：scorecard **4.80 S** / quality_truth 真实 **4.80 S**（无注水）/ visual **7.5/10** / 占位 0；
质量门禁 **10/10 优秀**；`generic_deep_check` STAR_WHACK_DEEP_OK。
