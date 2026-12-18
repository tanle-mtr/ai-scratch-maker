# AI 协作规范（从 gandi3 CLI 迁移的工作流纪律）

> 来源：`kukemc/gandi3`（MIT）的 `packages/cli/AGENTS.md` 与 CLI 文档。
> 我们**只迁移工作流纪律**，不复制其代码；实现全部是本 skill 自有代码。
> gandi3 的核心密度一句话：**guide-first → pull/edit/push → 真跑 → 看图 → 报告未测项**。

---

## 为什么需要这篇

我们这个 skill 反复出现同类问题：
- agent 写完 IR 构建通过、分数 S/A，但**从没看过自己生成的东西** → 开局白屏、角色不见、全叠一起都发现不了
- agent 不看手册就手写几千行 IR → 重复模式、死广播、间距重叠
- agent 报告「已完成」但不说哪些没验证 → 用户还得自己试

gandi3 把这些变成**硬纪律**：agent 必须读 guide、必须真跑、必须看图、必须报告没测的部分。

---

## 五条纪律

### 1. Guide-first（先读指南再动手）

gandi3：`gandi guide game` 是开工第一步——「folder layout, art, tile map, physics, camera, light, sound, tests」。

我们对应：

```bash
# 开工前必读（按题材挑，不要只读 SKILL.md）
references/golden-path.md            # 端到端黄金路径
references/quality-checklist.md      # 质量清单
references/agent-recipe.md           # 创作总控
references/intent-patterns.md        # 声明式逻辑层（别手搓积木）
references/github-benchmark.md       # 高质量标杆与深度审计
references/hard-requirements.md      # 29 条铁律
```

**规则**：任何题材的手册存在时先读对应册，再写第一行 IR。跳过 = 违规。

### 2. 优先用原生能力，别手搓替代

gandi3：「Choose native capabilities before writing your own: physics, lighting, particles, tile maps, and G camera for any scrolling world」。

我们对应：

| 想要的效果 | 用声明式 | 不要手搓 |
|---|---|---|
| 挤压拉伸/白闪/震屏 | `juice:` | 几十个 set_size / change_effect |
| 逐帧动画 | `animations:` + `derive_frames` | 手写切造型脚本 |
| 补间/相机 | `tween:` / `camera:` | 手写平滑逼近 |
| 计分/状态机/列表遍历 | `compile_intent` 的 12 原语 | 280 个 `set_variable` |
| 光照/粒子/震屏 | `engine_fx:` | 手写扩展注册 |
| 骨架 | `new_project` / `match_scaffold` | 从零写 IR |

**规则**：能用声明式字段表达的效果，手写积木一律视为违规。

### 3. Pull → Edit → Push（可回滚、可检测冲突）

gandi3：`gandi pull game` → 本地编辑 → `gandi push game`（带 CAS 冲突检测，别人改过就报冲突）。

我们对应：

```bash
# 1. 备份/基线
cp examples/my_game.yaml /tmp/my_game.base.yaml
# 2. 编辑（只改玩法差异与素材，别动骨架）
# 3. 重建 + 对账
python scripts/build_sb3.py --ir examples/my_game.yaml --out examples/output/my_game.sb3 --workdir /tmp/w
python scripts/check_broadcast_wiring.py examples/output/my_game.sb3
python scripts/quality_truth.py examples/output/my_game.sb3 --no-probe
```

**规则**：产物与 IR 必须同仓库同步；改动后必须重建并跑对账，不能「只改 YAML 不重建」。

### 4. 真跑 + 看图（最重要）

gandi3：`gandi run --frames 120 && gandi view --output shot.png`；「look at screenshots. Report what you did not test.」。

我们对应：

```bash
# 真跑 N 帧 + 截图（Playwright + 有头浏览器）
node scripts/render_shot.mjs examples/output/my_game.sb3 \
  --out /tmp/my_game.png --frames 120 \
  --inputs '{"clicks":[{"x":0,"y":-110}]}'

# 批处理全库（verify_project.sh 阶段 5.5 自动跑的就是这条）
node scripts/render_shot.mjs --batch --dir examples/output --outdir /tmp/shots --frames 120
```

然后**必须用看图工具打开 PNG 目视检查**：

- 标题页是否在、按钮是否可见
- 进入游戏后按钮是否消失、角色是否出现
- 角色是否全叠一起 / 跑出画面 / 大小离谱
- 数字是否完整显示（铁律1）、结算页是否有返回按钮（铁律7）

**规则**：交付前没有截图 = 未完成。截图看不出问题的，要在报告里写明。

> 技术说明：截图走「VM 真跑 N 帧 → 导出角色状态 → sb3 素材 DOM 渲染」，不依赖 WebGL，
> 能看到布局/位置/可见性/造型/大小；看不到 Gandi 式光照/粒子的最终像素（那需要 TurboWarp 浏览器）。

### 5. 报告未测项（诚实边界）

gandi3：「Report what you did not test.」CLI 指南里反复强调。

我们交付报告必须包含：

1. **做了什么**（改了哪些文件、加了什么声明式字段）
2. **验证了什么**（构建 / 四层校验 / 深网 / 门禁 / 截图路径）
3. **没验证什么**（例如：无头 VM 测不到 size/克隆/画笔/音频；自定义扩展工程只能在 TurboWarp 打开）
4. **已知问题 / 下一步**

模板：

```
## 验收
- validate 全过 / STAR_WHACK_DEEP_OK / 门禁 10/10
- VERIFY_PROJECT_OK 11/11（L1–L4 各 61/61）
- 截图：/tmp/x.png（标题页正常、游戏态按钮消失、9 星灵就位）

## 未验证
- 无头 VM 测不到画笔/音频/克隆外观
- engine_fx 扩展工程需 TurboWarp 浏览器打开，本环境只验证到构建+扩展嵌入
```

---

## 实证：这套闭环真的抓到了 5 个 bug（2026-12-18）

第一次给 star_whack 截图，**静态检查全绿**（validate 全过 / DEEP_OK / 门禁 10/10 /
质量真相 5.00 S / 深度 62 B），但看图立刻发现：

| # | 截图里看到的 | 根因 | 修法 |
|---|---|---|---|
| 1 | 顶部「分数 0 0 时间 4 9 最佳 0 0 0」挤成一坨，「分数」被切掉半截 | 三组 HUD 共用一套手填 x（-175/-25/105）+ size 95，总宽 497 > 480 | size 95→70、标签 90→70、x 重排 -155/9/140（总宽 440） |
| 2 | 同一个洞里叠 2~3 只星灵 | 缩回动画把 `目标y` 设成 `洞y-45`，行距只有 48px → 下沉穿到下一行 | 缩回改「原地 ghost 淡出」（每帧 +16，6 帧后 hide），不再下沉 |
| 3 | 时间停在「01」再也不动，**结算页永远不出现** | 倒计时 `时间 > 1` 才减 → 停在 1；`时间 < 1` 永不成立 | `时间 > 0` |
| 4 | 结算态还残留一只星灵 | 9 只克隆 + **本体**（原始角色也收到 `t_world` 广播、也走状态机）→ 第 9 洞多一只 | 加 `是克隆` 私有变量，`t_world` 开头 `if 是克隆=0 → stop this script`（铁律11） |
| 5 | 「再来一局」压着「返回首页」，署名压按钮 | 结算页/按钮/署名 三者的 y 没算过总高（68+62+40 > 可用 311px） | 面板 y=45、两按钮 -65/-122（size 88）、署名 -164（size 80） |

**教训**：
- 1/5 是「多组元素手填坐标没算总宽」——布局数学不进检查器，**只能看图**；
- 3 是**逻辑死循环**（条件写错一帧都不走到）——四层校验/深网/门禁全绿，**只有真跑到 60 秒才暴露**；
- 4 是**本体与克隆的广播重复执行**——铁律11 的老坑在新代码里又踩了一次；
- 这 5 个合并起来，就是「分数很高、作品却没真玩通」的典型样本。

**所以：交付前没跑 `render_shot.mjs` 看一张图，就不算完成。**

---

## 接入点

- 截图工具：`scripts/render_shot.mjs`（单文件 / `--batch` 全目录批处理；缺 Playwright 自动 SKIP，不阻断）
- **验收：阶段 5.5「截图自检」默认必过**（`verify_project.sh` 自动跑）：全库批处理，
  每件作品都要 `SHOT_OK` 且至少 1 个可见角色（`vis>=1`）；含自定义扩展（`extensionURLs`）的自动 SKIP。
  调试时 `--skip-shots` 可跳过。实测全库 62 件：60 OK / 2 SKIP（两个自带扩展的 demo）/ 2.5 分钟。
- 引擎效果：`scripts/expand_engine_fx.py` + `examples/engine_fx_demo.yaml`
- 深度审计：`scripts/depth_audit.py`（对标 Cyberpunk Ninja 的 100 分）

---

## 一句话

**别只让检查器绿；让 agent 真跑、真看图、真说没测什么。**
