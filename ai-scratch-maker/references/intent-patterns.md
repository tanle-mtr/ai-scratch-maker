# 意图模式库（Intent Patterns）· 让 agent 不再手搓积木

> 本文解决「agent 写的代码太烂」。
> 证据：`card_game.yaml` **4141 行 / 992 积木 / 280 个 set_variable**，代码质量 F 级 0/100。
> 根因：**agent 在手写机器码**——把"计分、遍历、状态切换"翻译成 `set_variable` + `if` 序列。
> 解法：**声明式逻辑层**。agent 写「要什么」，`scripts/compile_intent.py` 展开成积木。
> 类比：juice/animations/tweens/camera 展开表现层，本工具展开**逻辑层**。

---

## 1. 一句话对比

**手写（烂）**：
```yaml
# 40 行，还容易写错索引
- set_variable: {var: __i, value: 1}
- repeat_until:
    cond: {greater_than: [{var: __i}, {length_of_list: {list: 手牌}}]}
    do:
    - set_variable: {var: 当前牌, value: {item_of_list: {list: 手牌, index: 1}}}
    - change_variable: {var: 总和, by: {var: 当前牌}}
    - change_variable: {var: __i, by: 1}
```

**意图（好）**：
```yaml
- list_sum: {list: 手牌, output: 总和, op: sum, on: 计算}
```

**结果质量对比**（`scripts/refactor_ir.py` 实测）：
- `card_game.yaml`：F 级 0/100（4141 行，嵌套 25 层）
- 意图编译产物：A 级 93/100（319 行，91 积木，零警告构建）

---

## 2. 工作流（三步）

```bash
# 1. 写意图文件（几十行，见下方原语表）
cat > my_game.intent.yaml <<'EOF'
project:
  name: 我的游戏
  stage:
    backdrops: [{name: 背景, asset: assets/backdrop1.svg}]
intents:
  - scoreboard: {variable: 分数, increment: 10, on_event: 命中, goal: 100}
  - timer: {variable: 倒计时, duration: 60}
EOF

# 2. 编译成标准 IR
python scripts/compile_intent.py my_game.intent.yaml -o examples/my_game.yaml

# 3. 按正常流程构建 + 校验（产物是标准 IR，后续链路不变）
python scripts/build_sb3.py --ir examples/my_game.yaml --out examples/output/my_game.sb3 --workdir /tmp/w
python scripts/validate_sb3.py --sb3 examples/output/my_game.sb3
```

**关键**：编译产物是**标准 IR**，可以再用手写积木补充（`stage.scripts` 里追加），
也可以再叠 `juice:` / `animations:` 等表现层声明。两者不冲突。

---

## 3. 十二个意图原语

### §1 `scoreboard` 计分器
```yaml
- scoreboard:
    variable: 分数          # 计分变量名
    initial: 0              # 初值
    increment: 10           # 命中加分
    on_event: 命中          # 触发广播
    penalty: 5              # 可选：漏掉扣分
    miss_event: 漏掉        # 可选：扣分广播
    goal: 100               # 可选：过关阈值
    on_goal: 过关           # 可选：达标广播
    best: 最高分            # 可选：最高分变量
```
展开：初始化 + 事件加分/扣分 + 阈值判断 + 最高分更新。

### §2 `state_machine` 状态机
```yaml
- state_machine:
    variable: 游戏状态
    initial: 0
    states:
    - {name: 标题, on: 开始游戏, to: 1}
    - {name: 游戏中}
    - {name: 结算, on: 时间到, to: 2}
```
展开：每个带 `on`/`to` 的状态生成一段"收到广播→切状态→发'状态变化'"。

### §3 `timer` 计时器
```yaml
- timer:
    variable: 倒计时
    duration: 60
    on_start: 开始游戏
    on_zero: 时间到
    frame_event: 帧
```
展开：开始重置 + 每帧递减 + 归零广播。

### §4 `lives` 生命系统
```yaml
- lives:
    variable: 生命
    initial: 3
    on_hit: 受伤
    invincible_frames: 30   # 无敌帧，防连续扣血
    invincible_var: 无敌帧
    on_zero: 失败
```
展开：重置 + 受伤扣血（无敌帧保护）+ 无敌帧递减 + 归零广播。

### §5 `list_sum` 列表聚合
```yaml
- list_sum:
    list: 手牌
    output: 总和
    op: sum                 # sum / count / max / min
    on: 计算
```
展开：一次遍历算出结果。**替代 40 行手搓遍历。**

### §6 `list_traverse` 列表遍历
```yaml
- list_traverse:
    list: 手牌
    item_var: 当前牌
    index_var: __ti
    on: 遍历手牌
    do:                     # 对每项执行的积木（这里仍可手写）
    - {broadcast: 处理一张}
```
展开：1-based 索引遍历（Scratch 列表取项是 1-based，不是 0！）。

### §7 `random_pick` 随机抽取
```yaml
- random_pick:
    list: 奖品
    output: 抽中
    on: 抽奖
    done_event: 抽取完成
```
展开：`随机 1..长度` + `列表第N项`。**注意**：这是 `operator_random` 积木，
金铲铲那种需要可复现的 Park-Miller LCG 要手写（见第四十一册）。

### §8 `collisions` 坐标碰撞
```yaml
- collisions:
    a_x: 猫x                 # 角色A的x坐标变量名
    a_y: 猫y
    b_x: 鼠x
    b_y: 鼠y
    radius: 40
    on_hit: 抓到
```
展开：`abs(dx)<R and abs(dy)<R` 判定。
**为什么不用 `touching`**：无头 VM 没有 renderer，`touching` 测不到；坐标数学可测。
**前提**：agent 自己在脚本里维护 `猫x/猫y` 等坐标变量（编译器会自动声明）。

### §9 `tween_var` 变量缓动
```yaml
- tween_var:
    variable: 镜头x
    target: 玩家x
    rate: 0.2                # x += (target-x)*0.2
    frame_event: 帧
```
展开：每帧缓动。**铁律15 质感曲线**的标准实现。

### §10 `level_up` 关卡递进
```yaml
- level_up:
    score_var: 分数
    level_var: 关卡
    step: 10                 # 每 10 分升一关
    on: 得分
    on_level: 升级
    difficulty:              # 升关时联动难度
      下落速度: 1
```
展开：`分数 > 关卡*step-1` 判定升关 + 难度变量联动。
（Scratch 没有 `>=`，用 `> N-1` 实现整数阈值。）

### §11 `combo` 连击
```yaml
- combo:
    variable: 连击
    best_var: 最高连击
    timeout_frames: 60
    on_hit: 命中
```
展开：命中累加 + 帧计时超时归零 + 最高连击。

### §12 `dialogue` 对话队列
```yaml
- dialogue:
    lines: [你好, 第二句, 再见]
    index_var: 对话序号
    output: 当前台词
    on: 下一句
```
展开：逐句设置台词变量。**注意**：对话显示要配合自制聊天框角色（铁律2），
不要用 `say` 气泡。

---

## 4. 意图 + 手写 的混合写法

编译器产物的 `stage.scripts` 可以追加手写积木：

```yaml
# my_game.intent.yaml 里也可以直接写 stage.scripts
project:
  name: 混合示例
  stage:
    backdrops: [...]
    scripts:                    # 手写部分：绿旗初始化
    - - when_green_flag_clicked:
      - broadcast: 开始游戏
intents:                        # 意图部分：编译器生成
  - timer: {variable: 倒计时, duration: 60}
```

编译后两者都在 `stage.scripts` 里，不冲突。

---

## 5. 代码质量自检

每次编译完跑：

```bash
python scripts/refactor_ir.py examples/my_game.yaml
```

- 目标：**A 级，≥85 分**
- 出现 F/D 级 = 还有大量手搓，回去改成意图
- 关注「高频重复积木」，每个重复 ≥5 的模式都该提取成意图

---

## 6. 三条纪律

1. **超过 100 行手写脚本就必须考虑意图化**。4000 行 IR 一定是错的。
2. **重复 ≥5 次的积木模式 → 提取成意图或过程**，不要复制粘贴。
3. **变量名要有语义**：`v/c/i/tmp` 是 F 级代码，`剩余里程/当前牌` 是 A 级代码。

---

## 7. 边界：什么时候还是要手写

- **复杂算法**：斗地主牌型判定、Park-Miller LCG、DDA 体素射线——这些是领域逻辑，
  没有通用意图，手写 + 行为校验（已知答案断言）。
- **标志性交互**：平台跳跃的物理积分、音游判定窗口——见对应专项手册（第二十/三十八册）。
- **意图库的扩展**：如果你发现某个模式重复很多次，可以给它加一个新意图原语
  （在 `scripts/compile_intent.py` 的 `EXPANDERS` 里注册），这是**正向**的抽象积累。

---

## 8. 可直接编译的样例

> 编译器自动补两样东西，保证产物不是「只有接收帽、没人发」的死代码：
> - **帧驱动**：只要有意图监听 `帧`（timer/lives/tween/combo…），自动在舞台补一条
>   `绿旗 → forever { 广播 帧; wait 0.04 }`；
> - **hotkeys**：spec 顶层写 `hotkeys: { "1": 开始游戏, "2": 命中 }`，编译成
>   `when_key_pressed → broadcast` 的按键触发。
>
> 坑：YAML 1.1 里裸 `on:` 会被读成布尔 True（state_machine/list_sum 全拿不到事件名）——写 `"on":`。

- 输入：`references/example-intent.yaml`（12 原语全覆盖）
- 已编译产物：`examples/intent_demo.yaml`（320 行 / 91 积木，流程分 **100/100**）
  与 `examples/output/intent_demo.sb3`（133 块，四层校验 + 通用深网通过）

```bash
python scripts/compile_intent.py references/example-intent.yaml -o examples/intent_demo.yaml
python scripts/check_creation_flow.py examples/intent_demo.yaml   # 100/100
```
