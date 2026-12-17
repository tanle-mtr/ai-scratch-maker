# 对标 GitHub 高质量作品：Cyberpunk Ninja 解剖

> 为什么有这篇：用户说「质量还是不够高，参考 GitHub 上的高质量作品」。
> 我们找到并对标了 `dabslee/scratch-games` 里的 **Cyberpunk Ninja**（Scratch 3.0，90 角色 / 24,130 块）。
> 结论：**scorecard 已经饱和（它 4.75 S、我们 4.80 S），量不出差距；真正的差距是「架构深度」。**
> 新工具 `scripts/depth_audit.py` 把它量化：标杆 **100/100 A**，我们最好的 star_whack **42/100 C**。

---

## 0. 参考对象（只读参考，不复制）

| | |
|---|---|
| 仓库 | https://github.com/dabslee/scratch-games |
| 主工程 | `CyberpunkNinja/CyberpunkNinja.sb3`（12.4 MB） |
| 作者 | thebslee（Scratch 社区发布） |
| 许可 | **仓库无 LICENSE** → 只做阅读研究/引用事实，**不复制任何代码或素材** |
| 构建 | 自研 `scratchc`：用 Python 方言写 Scripts → 编译成积木；build hooks 用 Pillow/NumPy/SciPy 生成房间与音频；Playwright 无头 bot 试玩 |

同仓库还有：Pac-Man、Tetris、Ender's Game: Battle School、Stormlight Archives（均为 Scratch 2.0 作品）。

---

## 1. 量级对比（实测）

| 指标 | Cyberpunk Ninja | star_whack（我们） | platformer（我们） |
|---|---|---|---|
| 角色数（含舞台） | 90 | 23 | 4 |
| 积木总数 | **24,130** | 563 | 512 |
| 造型总数 | **2,863** | 97 | 7 |
| 最多造型的角色 | Dialogue **660**、Hotaru 267 | 数字字形 10 | 4 |
| 声音总数 | **123** | 8 | 7 |
| 自定义块定义 / 调用 | **327 / 839** | 2 / 2 | 0 / 0 |
| warp 过程 | 1,166 | 0 | 0 |
| 舞台全局变量 / 列表 | **244 / 98** | 12 / 2 | 40 / 7 |
| 列表总条目 | **9,542**（最大表 1,605 条） | 18 | — |
| 广播名 / 最大扇出 | 128 / **60（t_draw）** | 13 / 13 | — |
| 代码行（源） | ~12,000 行 Python 方言 | 622 行 IR | — |

**scorecard 的结果**：CN **4.75 S**，star_whack **4.80 S** —— 分不出来。六维在 4.5 以上全部饱和。
所以「质量不够高」不是 scorecard 能回答的问题；要换尺子。

---

## 2. 它「高质量」在哪：七条可迁移的架构做法

### ① 单主循环 tick 引擎（不是各角色各自 forever）
`scripts/stage.py` 的 `frame_step()` 是唯一主循环：
```
frame_step():
  frame += 1; read_input()
  ... 状态机（splash / title / menu / play / trans / dead）...
  play 时才：broadcast("t_player") → broadcast("t_world") → check_triggers() → weather() → phase_step()
  shake_step()
  broadcast("t_draw")
```
→ 60 个角色订阅 `t_draw`、40 个订阅 `clear`、31 个 `spawn`、30 个 `t_world`。
**所有实体在同一帧被驱动**，顺序确定、可暂停（hitstop 直接跳过 t_world/t_player）、可慢放。

我们现状（**2026-12-17 已改**）：star_whack 的 3 个 `forever` 改成了「舞台单主循环 → 广播 `t_world` / `t_draw` → 实体 `when_receive` 订阅」；顿帧由主循环跳过 `t_world` 实现（绘制帧照常）。platformer / fruit_basket 等模板仍是各角色各自 `forever`。

### ② 数据驱动：关卡/对象/对白全在列表里
- `R_GRID`（87 个房间）`R_LEVEL` `R_CH` `R_L/R/U/D`（连通）`R_BOSS`
- `O_TYPE/O_X/O_Y/O_A/O_B`（441 个对象）
- `DL_TEXT/DL_NAME/DL_PORT/DL_SPK/DLL_W/DLL_N`（535/1605 条对白）

换关卡 = 改数据（`src/levels.py` → hooks 填表），不是改脚本。

### ③ 过程化复用：327 个自定义块，839 次调用
`Hotaru` 一个角色 57 个过程、`Daimyo` 24 个；跨 sprite 共享代码用 `from lib.enemy import *`
（编译期展开成每个角色的过程）。**没有复制粘贴的积木段。**

### ④ 逐帧动画做到极致
2863 张造型：对话 660 张（每句一张）、主角 267 张（跑/跳/斩/受击…）、Boss 181 张…
像素画以 4×4 PNG 像素画出 1 个美术像素（`costume_defaults.scale=4`），34 色板 + 自制等宽字体（Shinobi Mono）。

### ⑤ 音乐是 28 个 Music_* 角色，各带鼓轨
`Music_*_drums` 与 `Music_*` 两套角色、`music / music_vol / drums` 三条广播 → 每章一首多轨曲。
加上 123 个音效。

### ⑥ 编译期常量 + 构建钩子
`scratch.toml` 里 `[consts] C_G=1.5  C_JUMP=16.5 ...` 编译时写死数字；
`src/hooks.py` 从关卡数据反推常量（房间号、出生点、音效长度）、生成动画表/攻击表/特效表。

### ⑦ 无头 Playwright 试玩
`tools/playtest/` 在 Chromium + scratch-vm 里跑 bot 真玩 —— 不只是「能加载」，而是「玩得通」。

---

## 3. 新尺子：`scripts/depth_audit.py`

量「架构深度」六项（阈值参照标杆的对数尺度）：

| 维度 | 满分 | 满分线 | 标杆实测 |
|---|---|---|---|
| 过程化（定义数） | 25 | ≥20 | 327 |
| 数据驱动（列表总条目） | 25 | ≥200 | 9,542 |
| 广播架构（最大扇出） | 15 | ≥10 | 60 |
| 动画帧（造型总数） | 15 | ≥200 | 2,863 |
| 音效音乐（声音数） | 10 | ≥30 | 123 |
| 状态规模（全局变量） | 10 | ≥60 | 244 |

跑分（2026-12-17）：

| 作品 | 深度分 | 级 |
|---|---|---|
| Cyberpunk Ninja（标杆） | **100** | A |
| strategy_replicas | 45 | C |
| **star_whack（已升级）** | **42** | C |
| star_whack（升级前） | 29 | D |
| platformer | 24 | D |
| fruit_basket | 18 | D |

---

## 4. 这一版吸收了什么

| 吸收的做法 | 落到哪里 |
|---|---|
| tick 引擎 | star_whack：舞台加主循环 `forever{ 冻结>0?冻结-1 : broadcast t_world; broadcast t_draw }`；星灵克隆 `forever` → `when_receive t_world`，星杖 `forever` → `when_receive t_draw`；冻结 4→2（真顿帧 2 帧 ≈66ms） |
| 数据驱动表 | star_whack 的 9 个洞位改从 `洞xs` / `洞ys` 两张舞台列表读（`repeat 9` + `item_of_list`）；关卡配置 5 张表（关卡节奏/停留/通关目标/暗星阈值/星灵分值，53 格） |
| v2 内容深度 | 三种星灵（普通 1 分 / 彩星 ×3 / 暗星 −2 分断连击）；状态机拆 3 个过程（共 6 定义 / 6 调用）；音效 8→12；造型 97→101；深度 42 → 62（B）|
| 过程化 | star_whack 新增 2 个自定义块：舞台 `重置一局`、星灵 `命中结算`（点击事件体从 14 块变成 1 个 call） |
| 新尺子 | `scripts/depth_audit.py` |
| 修尺子① | `audit_assets.py`：PNG 改按**颜色数**判（像素画/文字图压缩率极高，字节小 ≠ 占位）。CN 的占位素材 1979 → 6 |
| 修尺子② | `quality_truth.py`：重复造型只在「≥2 个重复且占比≥50% 且总数≤50」才判注水（真作品有 hold frame：CN 26 个角色都有重复造型，占比 0.01–0.53） |

**数字对照**：CN 的 `quality_truth` 从「C 2.85 / 视觉 0.5（1979 占位）」变成 **4.55 S / 视觉 7.2（6 占位）**——
说明之前是尺子错了，不是它注水。

---

## 5. 还没追上（路线图）

| 差距 | 说明 | 难度 |
|---|---|---|
| ~~tick 引擎~~ ✅ | star_whack 已改（t_world / t_draw 主循环 + 顿帧跳过）；还差 暂停/慢放 菜单、t_player 拆分 | — |
| 多房间数据 | 房间网格表 + 连通表 + 对象表（`src/levels.py` 那种生成器） | 中高 |
| 多轨音乐 | 每章一首 + 鼓轨角色 | 中 |
| 对话系统 | 头像 + 打字机 + 逐句（660 造型） | 中 |
| 像素画 + 字体 | 4×4 缩放、34 色板、自制等宽字体 | 高 |
| 工程体量 | 12,000 行脚本、327 过程 —— 这是「作品级」投入，不是模板级 | 高 |

**结论：scorecard 4.8 只是「合格线」，depth_audit 才量得出是不是「作品」。**
下一步优先级：tick 引擎 → 数据驱动房间表 → 多轨音乐 / 对话。
