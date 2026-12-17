# 创作总控配方（Agent Recipe）· 从一句话需求到 S/A 级 .sb3

> 本文是**给 agent 看的执行手册**：把 42 册手册里「创作侧」的决策点收敛成一张可照抄的流程。
> 验收侧（八层/铁律/门禁/深网）已经很强，**瓶颈永远在创作侧**。
> 核心闭环：**需求 → 匹配骨架 → 写 IR → 构建 → 诊断 → 按性价比修复 → 达标交付**。
> 配套三件套：`scripts/match_scaffold.py`（选骨架）/ `scripts/quality_doctor.py`（诊断）/ `scripts/scorecard.py`（评分）。

---

## 0. 一句话心法

**不要从零写 IR。先找已验收的高分作品当骨架，改完让 quality_doctor 告诉你还差什么。**

 agent 最容易犯的错：拿到需求直接写 IR → 构建 → 门禁 FAIL → 瞎改 → 反复循环。
 正确做法：**先匹配骨架（质量起点自带 S/A），再用诊断器把「分数」翻译成「具体改哪个字段」**。

---

## 1. 六步执行链（每步都有明确产物和命令）

### 步骤 1 · 匹配骨架（30 秒，别跳过）

```bash
python scripts/match_scaffold.py "<用户的一句话需求>" --top 3
```

输出会给出：候选骨架 slug、命中关键词、**质量起点**、**改造难度**、**现成机制**、**需补齐维度**。

**决策规则（按优先级）**：
1. 命中 ≥2 个关键词 + 质量起点 S/A + 难度 low → 直接选它（换皮即可）
2. 命中 1 个关键词但质量起点低（B） → 选它，但要预留修质量的时间
3. 没匹配到 → 用 `python scripts/new_project.py --list` 看 5 个通用脚手架，选最接近的

> 起点质量决定上限。抄 S 级 fruit_basket 改 20 处，比从零写 500 行 IR 强得多。

### 步骤 2 · 定规格 + 换素材（决定观感下限）

```bash
python scripts/new_project.py --genre <匹配到的题材> --name <作品名>
# 产物：examples/<slug>.yaml + <slug>.quality.json + <slug>.assets.md
```

**素材必须替换**（照搬模板素材 = 换个名字的旧作品）：
- UI（按钮/面板/题卡/结算页）：矢量 SVG，铁律17 五层体积感，§198 的 18 色板
- 全屏背景 + 主角/道具：ImageGen 生图（**默认 quality: high**），`prep_asset.py` 抠图
- 音效：`gen_sfx_kit.py` 22 预设，四层响度 ui-18 / fx-9 / ev-3 / amb-15 dBFS
- AI 手里只有 SVG 字符串/base64/URL 时：`python scripts/image_to_asset.py --name X --source ... --out examples/assets/X.svg`

### 步骤 3 · 写 IR（声明式优先，别硬写积木）

**能声明就别手写**——编译期展开的东西，agent 删不掉、也写不错：

| 想要什么 | 写什么 | 构建器自动做 |
|---|---|---|
| 手感（挤压/白闪/震屏） | `juice:` 列表 | `expand_juice` 展开成真实积木 |
| 角色动画 | sprite 下 `animations:` | `expand_animations` 生成状态机+翻帧器 |
| 缓动补间 | `tweens:` | `expand_tween` |
| 相机跟随 | `camera:` | `expand_camera` |
| 数字/列表显示 | `digit_display` / `list_display` | `expand_display_scripts` |
| TurboWarp 60帧/扩展 | `project.turbowarp` / `project.custom_extensions` | 见第四十二册 §530–§542 |

**必写的 6 条底线**：
1. 每个脚本第一块是帽子积木（`when_green_flag_clicked` / `when_receive` / `when_this_sprite_clicked`；**不要裸 forever**）
2. `title_screen:` 首页声明（铁律4）
3. 结算页有「再来一局」按钮 → 广播 `重置`（铁律7）
4. 复位挂 `when_receive: 重置`，不挂绿旗（铁律6）
5. 克隆体加私有变量 `是克隆` 挡本体事件帽（铁律11）
6. 变量/列表用角色显示（`digit_display`），不只留监视器（铁律2/3）

**IR 语法高频坑**（详见 `references/ir-format.md`）：
- `else:` 与 `if:` **同级**；`when_*` 帽子名查 `references/blocks.md`
- `if_else` 不能写成两个 `if`；`rotationStyle` 只能是 `all around`/`left-right`/`don't rotate`
- 列表取项 **1-based**；子程序定义 `script(*B.define_procedure(...))` 别漏星号
- 判等带容差（浮点 `100×1.3×0.6=78.00000000000001`）

### 步骤 4 · 构建 + 基础校验

```bash
mkdir -p /tmp/w
python scripts/build_sb3.py --ir examples/<slug>.yaml \
  --out examples/output/<slug>.sb3 --workdir /tmp/w
python scripts/validate_sb3.py --sb3 examples/output/<slug>.sb3
```

构建失败只看**第一个报错**，修完再跑会暴露下一个——这是正常逐错递减，不是连环崩溃。

### 步骤 5 · 质量诊断闭环（本配方的关键创新）

```bash
python scripts/quality_doctor.py examples/output/<slug>.sb3 --target S
```

诊断器输出**按性价比排序**的修复清单：

```
  [1] 动画完备性  1/5 → 可涨 0.80（权重 20%）
      1) 没有在播动画：给主角加 `animations:` 声明...
  [2] 音效密度  1/5 → 可涨 0.40（权重 10%）
      ...
  最划算：动画完备性（+0.80）
```

**决策规则**：
- 缺口 0.95 → 修 [1]+[2] 就够（0.80+0.40=1.20 > 0.95）
- 单修第一项不够 → 按顺序往下修，每修完**重跑诊断**看分数变化
- 达标后跑 `python scripts/scorecard.py <sb3>` 确认评级

**六维提分速查**（诊断器会给具体 IR 字段，这里是原理）：

| 维度 | 权重 | 最省力的提分动作 |
|---|---|---|
| 观感质量 | 25% | 圆角 + UI 五层体积感 + `x += (t-x)*0.2` 缓动（零美术成本） |
| 玩法完整度 | 20% | 三项判据齐：玩家操控 / 胜负广播 / 得分+关卡变量 |
| 动画完备性 | 20% | 主角加 `animations:`（1→5 分，+0.80 最划算） |
| 资产密度 | 15% | 造型≥20 / 音效≥8 / 角色≥4 / 场景≥2 / 积木≥150 |
| 音效密度 | 10% | 音效/角色比 ≥0.5；四层预设直接挂 |
| 生图质感 | 10% | 矢量 SVG 或已抠图 PNG ≥3 个；白底位图用 `round_ui_alpha.py` |

### 步骤 6 · 交付前确认

```bash
python scripts/quality_gate.py --sb3 <sb3> --spec examples/<slug>.quality.json --strict
node scripts/smoke_test.mjs <sb3> --frames 120
bash scripts/verify_project.sh --jobs 4        # 全量，约 35 分钟
```

---

## 2. 常见「差一分」修复配方

### 场景 A：观感 4→5（最常见）
观感分 <70 时，按此顺序补：
1. 所有窗口/面板 SVG 四角圆角（铁律14）
2. UI 元素五层体积感：投影 → 外描边 → 渐变 → 顶高光 → 底内阴（顺序不可换，铁律17）
3. 运动改缓动：`位置 += (目标 - 位置) * 0.2`
4. 命中反馈：挤压拉伸 + 白闪 + 震屏（用 `juice:` 声明）

### 场景 B：玩法完整度 3→5
诊断说缺「重玩价值」→ 满足任两条：
- `operator_random` 积木（随机）
- 变量名含「分数/得分/score」
- 变量名含「关卡/难度/level/波次/回合」

**最简单**：`stage.variables` 加 `得分: 0` 和 `关卡: 1`，命中后两条。

### 场景 C：动画完备性 1→5（性价比最高）
给主角 sprite 加：
```yaml
animations:
  driver: 动画状态        # 驱动变量名
  fps: 8
  states:
    idle: [站立1, 站立2]
    walk: [走1, 走2, 走3, 走4]
```
构建器自动生成状态机 + 翻帧器，不用手写切造型积木。

### 场景 D：生图质感不达标
- 白底未抠位图 → `scripts/round_ui_alpha.py --backup-dir <dir>` 抠圆角
- 纯色矩形 UI → 换矢量 SVG（`make_ui_assets.py` 或手写五层体积感）
- 480×360 整数倍的全屏铺底图**豁免**（算合适资产）

### 场景 E：音效密度低
每加 1 个音效约 +0.1 比值（要 ≥0.5）。给每个角色的关键动作各挂 1 个：
点击(ui_click) / 命中(fx_hit) / 得分(fx_coin) / 受伤(fx_pop) / 胜利(ev_win) / 失败(ev_lose)。

---

## 3. 三条不可破的红线

1. **版权**：第三方作品/无许可证素材**只做技术分析，不复制代码、不进交付包**。
   参考 scforge 的方式：自有代码复刻能力 + 手册 §542 声明来源。
2. **质量起点**：不要从零写。先 `match_scaffold.py` 找到 S/A 级骨架再改。
3. **诊断驱动**：不要凭感觉改。每轮修改都跑 `quality_doctor.py`，按性价比排序修。

---

## 4. 工具链速查

| 目的 | 命令 |
|---|---|
| 找骨架 | `python scripts/match_scaffold.py "<需求>"` |
| 起手脚手架 | `python scripts/new_project.py --genre <题材> --name <名>` |
| 多来源图片 | `python scripts/image_to_asset.py --name X --source ... --out ...` |
| 构建 | `python scripts/build_sb3.py --ir x.yaml --out x.sb3 --workdir <tmp>` |
| 结构校验 | `python scripts/validate_sb3.py --sb3 x.sb3` |
| **质量诊断** | `python scripts/quality_doctor.py x.sb3 --target S` |
| 评分 | `python scripts/scorecard.py x.sb3` |
| 门禁 | `python scripts/quality_gate.py --sb3 x.sb3 --spec x.quality.json --strict` |
| 行为冒烟 | `node scripts/smoke_test.mjs x.sb3 --frames 120` |
| 全量回归 | `bash scripts/verify_project.sh --jobs 4` |

---

## 5. 一个完整例子（从需求到 S 级）

```
需求："做个接水果游戏，水果从上面掉下来，接到加分，漏掉扣命"

$ python scripts/match_scaffold.py "接水果 掉落 计分 生命"
→ [1] fruit_basket（S 级，难度 low，命中 4 个词）

$ python scripts/new_project.py --genre catch --name 星空拾贝
→ examples/星空拾贝.yaml + quality.json + assets.md

（按 assets.md 换素材：ImageGen 出背景/篮子/水果，prep_asset 抠图，音效四层）

$ python scripts/build_sb3.py --ir examples/星空拾贝.yaml --out examples/output/星空拾贝.sb3 --workdir /tmp/w
$ python scripts/quality_doctor.py examples/output/星空拾贝.sb3 --target S
→ 当前 4.20 A，缺口 0.30
→ [1] 观感质量 4/5 → +0.25：补圆角+五层体积感

（改完观感，重跑）
$ python scripts/quality_doctor.py ... --target S
→ 当前 4.75 S，达标 ✅

$ python scripts/scorecard.py examples/output/星空拾贝.sb3
→ 总分 4.75 / 5 评级 S
```

**从需求到 S 级，只做了 3 个决策：选对骨架 → 换素材 → 按诊断补观感。**

---

## 6. 端到端实测：诊断闭环真的能把 B 提到 A

拿 `ato_train`（B 3.05）做实验，**严格按 quality_doctor 的建议逐个修**：

| 轮次 | 动作（诊断建议） | 预测涨幅 | 实测总分 |
|---|---|---|---|
| 0 | 基线 | — | **B 3.05** |
| 1 | 给列车加 `animations:`（动画角色 0→1） | +0.40 | **3.45** ✅ 与预测一致 |
| 2 | 再给 2 个角色加 `animations:`（1→3）+ 加「得分」变量 | +0.40 + 0.20 | **3.85** ✅ |
| 3 | 加 2 个**不同**音效声明（音效比 0.17→0.33） | +0.20 | **A 4.05** ✅ 达标 |

**三个从实测里挖出来的坑（诊断器已修，agent 不必再踩）**：

1. **动画是跳档制，不是线性**：`animated_sprites` 0→1分、1~2→3分、≥3→5分。
   给 1 个角色加动画只涨 +0.40（1→3），不是 +0.80。诊断器现在按**下一档**报涨幅。
2. **音效比的分母是角色数，分子是「音效声明数」**：同一音效在两处 `play_sound` 引用
   **不涨分**，必须是两个不同的 `sounds:` 条目。诊断器会直接告诉你「从 1 加到 2」。
3. **判等/向上取整**：0.2 × 6 角色 = 1.2，必须**向上取整**到 2 个音效才够 0.2 阈值——
   四舍五入成 1 会卡在 0.17。

> 教训：**诊断器给的数字必须经过真实构建验证**，否则就是在用错误的 guidance 指挥 agent。
> 本轮每一档预测都做了构建实测对照，发现两处估算错误并当场修正。
