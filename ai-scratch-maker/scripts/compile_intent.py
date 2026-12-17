#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""意图编译器：agent 写「要什么」，编译器生成「怎么写积木」。

为什么必须有这一层：
  看 examples/card_game.yaml —— 4141 行、280 个 set_variable、185 个 var。
  这是让 agent 手搓机器码：又长又重复，前后矛盾是必然的。
  但真正的高层意图其实很短：
    · 计分器：命中 +10，漏掉 -1，达到 100 过关
    · 状态机：标题→游戏→结算，各状态切换
    · 列表遍历：遍历手牌算出牌型
  本编译器把这些**意图**展开成标准 IR 积木，agent 不再手搓 set_variable。

类比：juice/animations/tweens/camera 是「表现层声明式展开」，本工具是「逻辑层声明式展开」。

支持的意图（详见 references/intent-patterns.md）：
  - scoreboard      计分器（加分/扣分/阈值过关/最高分）
  - state_machine   状态机（状态变量 + 切换广播 + 各状态逻辑）
  - timer           倒计时/正计时（归零触发）
  - lives           生命系统（受伤/无敌帧/归零失败）
  - list_sum        列表求和/计数/最值
  - list_traverse   列表遍历（对每项做事）
  - random_pick     随机抽取（含权重）
  - collisions      坐标碰撞检测（不用 touching 积木）
  - tween_var       变量缓动（x += (target-x)*0.2）
  - level_up        关卡递进（阈值升关 + 难度参数联动）
  - dialogue        对话队列（逐句显示）
  - combo           连击系统（连击数 + 超时重置）

用法：
    python scripts/compile_intent.py intents.yaml -o examples/my_game.yaml
    python scripts/compile_intent.py intents.yaml --print      # 只打印展开后的 IR
    python scripts/compile_intent.py --list                    # 列出所有意图原语

输入格式（intents.yaml）：
    project:
      name: 我的游戏
    intents:
      - scoreboard:
          variable: 分数
          increment: 10
          on_event: 命中
          goal: 100
          on_goal: 过关
    assets:            # 可选：直接透传到产物的素材定义
      ...
"""
import argparse
import copy
import json
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))

PRIMITIVES = [
    "scoreboard", "state_machine", "timer", "lives", "list_sum",
    "list_traverse", "random_pick", "collisions", "tween_var",
    "level_up", "dialogue", "combo",
]


# ---------------------------------------------------------------------------
# 积木构造 helper：保证所有意图生成的积木格式一致
# ---------------------------------------------------------------------------
def setv(name, value):
    return {"set_variable": {"var": name, "value": value}}


def changev(name, by):
    return {"change_variable": {"var": name, "by": by}}


def var(name):
    return {"var": name}


def item(list_name, idx=1):
    return {"item_of_list": {"list": list_name, "index": idx}}


def on_broadcast(msg):
    return {"when_receive": {"message": msg}}


def broadcast(msg):
    return {"broadcast": {"message": msg}}


def if_then(cond, body):
    return {"if": {"cond": cond, "do": body}}


def equals(a, b):
    return {"equals": [a, b]}


def gte(a, b):
    return {"greater_than": [a, {"add": [b, 0]}]}  # ≥ 用 > 近似（见手册）


def add(a, b):
    return {"add": [a, b]}


# ---------------------------------------------------------------------------
# 各意图的展开器
# ---------------------------------------------------------------------------
def _scoreboard(cfg, ctx):
    """计分器：初始化 + 事件加分 + 阈值过关 + 最高分。"""
    v = cfg["variable"]
    inc = cfg.get("increment", 10)
    evt = cfg.get("on_event")
    goal = cfg.get("goal")
    scripts = []
    if evt:
        body = []
        if cfg.get("penalty") and cfg.get("miss_event"):
            body.append(if_then(
                {"equals": [var("事件类型"), "miss"]},
                [changev(v, -abs(cfg["penalty"]))]))
        body.append(changev(v, inc))
        if goal:
            body.append(if_then(
                {"greater_than": [var(v), goal - 1]},
                [broadcast(cfg.get("on_goal", "过关"))]))
        scripts.append([on_broadcast(evt)] + body)
    if cfg.get("best"):
        best = cfg["best"]
        scripts.append([on_broadcast("重置"), if_then(
            {"greater_than": [var(v), var(best)]},
            [setv(best, var(v))])])
    ctx.setdefault("stage_vars", {})[v] = cfg.get("initial", 0)
    if goal:
        ctx["stage_vars"][cfg.get("goal_var", "过关目标")] = goal
    if cfg.get("best"):
        ctx["stage_vars"][cfg["best"]] = 0
    return scripts


def _state_machine(cfg, ctx):
    """状态机：状态变量 + 各状态的切换入口。"""
    sv = cfg.get("variable", "游戏状态")
    states = cfg["states"]           # [{name: 标题, on: 开始游戏, to: 游戏}, ...]
    ctx.setdefault("stage_vars", {})[sv] = cfg.get("initial", 0)
    scripts = []
    for i, st in enumerate(states):
        if "on" in st and "to" in st:
            scripts.append([
                on_broadcast(st["on"]),
                setv(sv, st["to"]),
                broadcast("状态变化"),
            ])
    ctx["state_map"] = {s["name"]: s.get("value", i) for i, s in enumerate(states)}
    return scripts


def _timer(cfg, ctx):
    """倒计时：初值 + 每帧递减 + 归零触发。"""
    v = cfg.get("variable", "倒计时")
    dur = cfg.get("duration", 60)
    ctx.setdefault("stage_vars", {})[v] = dur
    on_zero = cfg.get("on_zero", "时间到")
    frame = cfg.get("frame_event", "帧")
    scripts = [[
        on_broadcast(cfg.get("on_start", "开始游戏")),
        setv(v, dur),
    ], [
        on_broadcast(frame),
        if_then({"greater_than": [var(v), 0]}, [
            changev(v, -1),
            if_then({"equals": [var(v), 0]}, [broadcast(on_zero)]),
        ]),
    ]]
    return scripts


def _lives(cfg, ctx):
    """生命系统：受伤扣血 + 无敌帧 + 归零失败。"""
    v = cfg.get("variable", "生命")
    init = cfg.get("initial", 3)
    ctx.setdefault("stage_vars", {})[v] = init
    iframe = cfg.get("invincible_var", "无敌帧")
    ctx["stage_vars"][iframe] = 0
    scripts = [[
        on_broadcast(cfg.get("on_start", "开始游戏")),
        setv(v, init), setv(iframe, 0),
    ], [
        on_broadcast(cfg.get("on_hit", "受伤")),
        if_then({"equals": [var(iframe), 0]}, [
            changev(v, -1),
            setv(iframe, cfg.get("invincible_frames", 30)),
            if_then({"equals": [var(v), 0]},
                    [broadcast(cfg.get("on_zero", "失败"))]),
        ]),
    ], [
        on_broadcast(cfg.get("frame_event", "帧")),
        if_then({"greater_than": [var(iframe), 0]}, [changev(iframe, -1)]),
    ]]
    return scripts


def _list_sum(cfg, ctx):
    """列表求和/计数/最值：一次遍历算出结果。"""
    src = cfg["list"]
    out = cfg.get("output", "结果")
    op = cfg.get("op", "sum")           # sum/count/max/min
    ctx.setdefault("stage_vars", {})[out] = 0
    idx = cfg.get("index_var", "__li")
    ctx["stage_vars"][idx] = 1
    init = 0 if op in ("sum", "count") else -1e9 if op == "max" else 1e9
    body = [
        setv(out, init), setv(idx, 1),
        {"repeat_until": {
            "cond": {"greater_than": [var(idx), {"length_of_list": {"list": src}}]},
            "do": [
                {"if": {"cond": (
                    {"greater_than": [item(src, 1), var(out)]} if op == "max" else
                    {"less_than": [item(src, 1), var(out)]} if op == "min" else
                    equals(1, 1)),  # 恒真条件：不用 literal（不是合法积木）
                    "do": ([setv(out, item(src, 1))] if op in ("max", "min") else
                           [changev(out, 1 if op == "count" else item(src, 1))])}},
                changev(idx, 1),
            ],
        }},
    ]
    return [[on_broadcast(cfg.get("on", "计算")), *body]]


def _list_traverse(cfg, ctx):
    """列表遍历：对每项执行动作（用索引变量，不靠克隆）。"""
    src = cfg["list"]
    idx = cfg.get("index_var", "__ti")
    ctx.setdefault("stage_vars", {})[idx] = 1
    body = [
        setv(idx, 1),
        {"repeat_until": {
            "cond": {"greater_than": [var(idx), {"length_of_list": {"list": src}}]},
            "do": [
                setv(cfg.get("item_var", "当前项"), item(src, 1)),
                *cfg.get("do", []),
                changev(idx, 1),
            ],
        }},
    ]
    ctx.setdefault("stage_vars", {})[cfg.get("item_var", "当前项")] = ""
    return [[on_broadcast(cfg.get("on", "遍历")), *body]]


def _random_pick(cfg, ctx):
    """随机抽取：从列表随机取一项（1-based，用 operator_random）。"""
    src = cfg["list"]
    out = cfg.get("output", "抽中")
    ctx.setdefault("stage_vars", {})[out] = ""
    idx = cfg.get("index_var", "__ri")
    ctx["stage_vars"][idx] = 1
    scripts = [[
        on_broadcast(cfg.get("on", "抽取")),
        setv(idx, {"random": [1, {"length_of_list": {"list": src}}]}),
        setv(out, item(src, 1)),
        broadcast(cfg.get("done_event", "抽取完成")),
    ]]
    return scripts


def _abs(v):
    """绝对值：Scratch 没有 abs 积木，用 operator_mathop(OPERATOR='abs')。"""
    return {"mathop": {"operator": "abs", "num": v}}


def _collisions(cfg, ctx):
    """坐标碰撞：用 abs(dx)<R and abs(dy)<R，不用 touching（无头可测）。

    要求 agent 自己维护两个角色的坐标变量（如 猫x/猫y、鼠x/鼠y），
    因为 sensing_of（角色属性读取）依赖 renderer，无头环境不可测。
    """
    ax, ay = cfg["a_x"], cfg["a_y"]
    bx, by = cfg["b_x"], cfg["b_y"]
    radius = cfg.get("radius", 40)
    hit = cfg.get("on_hit", "碰撞")
    dx = {"subtract": [var(ax), var(bx)]}
    dy = {"subtract": [var(ay), var(by)]}
    return [[
        on_broadcast(cfg.get("frame_event", "帧")),
        if_then(
            {"and": [
                {"less_than": [_abs(dx), radius]},
                {"less_than": [_abs(dy), radius]},
            ]},
            [broadcast(hit)],
        ),
    ]]


def _tween_var(cfg, ctx):
    """变量缓动：v += (target-v)*rate。"""
    v, target = cfg["variable"], cfg["target"]
    rate = cfg.get("rate", 0.2)
    ctx.setdefault("stage_vars", {})[v] = cfg.get("initial", 0)
    ctx["stage_vars"].setdefault(target, cfg.get("target_initial", 0))
    return [[
        on_broadcast(cfg.get("frame_event", "帧")),
        setv(v, {"add": [var(v), {"multiply": [
            {"subtract": [var(target), var(v)]}, rate]}]}),
    ]]


def _level_up(cfg, ctx):
    """关卡递进：分数达阈值升关 + 联动难度变量。"""
    score, level = cfg["score_var"], cfg.get("level_var", "关卡")
    step = cfg.get("step", 10)
    ctx.setdefault("stage_vars", {})[level] = 1
    # 用「分数 > 关卡*step - 1」判断升关（等价 >= 关卡*step，
    # 因为 Scratch 没有 >= 积木，用 > (N-1) 实现整数阈值）
    scripts = [[
        on_broadcast(cfg.get("on", "得分")),
        if_then(
            {"greater_than": [var(score), {"multiply": [var(level), step - 1]}]},
            [changev(level, 1), broadcast(cfg.get("on_level", "升级"))] +
            [setv(k, {"add": [var(k), d]}) for k, d in (cfg.get("difficulty") or {}).items()],
        ),
    ]]
    return scripts


def _combo(cfg, ctx):
    """连击：命中累加 + 帧计时超时重置。"""
    v = cfg.get("variable", "连击")
    best = cfg.get("best_var", "最高连击")
    timeout = cfg.get("timeout_frames", 60)
    ctx.setdefault("stage_vars", {})[v] = 0
    ctx["stage_vars"][best] = 0
    timer = cfg.get("timer_var", "连击计时")
    ctx["stage_vars"][timer] = 0
    return [[
        on_broadcast(cfg.get("on_hit", "命中")),
        changev(v, 1),
        setv(timer, timeout),
        if_then({"greater_than": [var(v), var(best)]}, [setv(best, var(v))]),
    ], [
        on_broadcast(cfg.get("frame_event", "帧")),
        if_then({"greater_than": [var(timer), 0]}, [
            changev(timer, -1),
            if_then({"equals": [var(timer), 0]}, [setv(v, 0)]),
        ]),
    ]]


def _dialogue(cfg, ctx):
    """对话队列：逐句显示，点击推进。"""
    lines = cfg["lines"]
    idx = cfg.get("index_var", "对话序号")
    out = cfg.get("output", "当前台词")
    ctx.setdefault("stage_vars", {})[idx] = 1
    ctx["stage_vars"][out] = ""
    body = [setv(idx, 1)]
    for i, line in enumerate(lines):
        body.append(if_then({"equals": [var(idx), i + 1]}, [setv(out, line)]))
    body.append(changev(idx, 1))
    return [[on_broadcast(cfg.get("on", "下一句")), *body]]


EXPANDERS = {
    "scoreboard": _scoreboard, "state_machine": _state_machine,
    "timer": _timer, "lives": _lives, "list_sum": _list_sum,
    "list_traverse": _list_traverse, "random_pick": _random_pick,
    "collisions": _collisions, "tween_var": _tween_var,
    "level_up": _level_up, "combo": _combo, "dialogue": _dialogue,
}


def compile_intents(spec):
    """把意图列表编译成标准 IR。"""
    if not isinstance(spec, dict) or "project" not in spec:
        raise ValueError("输入必须含 project 键")
    intents = spec.get("intents") or []
    if not intents:
        raise ValueError("intents 为空，没有可编译的意图")
    ctx = {"stage_vars": {}, "state_map": {}, "stage_lists": {}}
    scripts = []
    # 先扫描意图引用的列表/变量，统一在舞台声明
    # （避免构建器警告「未声明，自动创建为局部变量」——局部作用域会让多角色协作失效）
    for item in intents:
        if not isinstance(item, dict):
            continue
        cfg = next(iter(item.values()))
        if not isinstance(cfg, dict):
            continue
        if cfg.get("list"):
            ctx["stage_lists"].setdefault(cfg["list"], cfg.get("list_initial", []))
        # 坐标/难度等由 intent 引用的变量，也要显式声明
        for key in ("a_x", "a_y", "b_x", "b_y", "target", "score_var", "index_var"):
            if cfg.get(key):
                ctx["stage_vars"].setdefault(cfg[key], 0)
        for k, d in (cfg.get("difficulty") or {}).items():
            ctx["stage_vars"].setdefault(k, 0)
    for item in intents:
        if not isinstance(item, dict) or len(item) != 1:
            raise ValueError("每个意图必须是 {意图名: 配置} 的单键对象：%r" % (item,))
        name, cfg = next(iter(item.items()))
        if name not in EXPANDERS:
            raise ValueError("未知意图 %r；可用：%s" % (name, ", ".join(PRIMITIVES)))
        scripts.extend(EXPANDERS[name](cfg, ctx) or [])

    # 组装标准 IR：舞台承接所有变量与脚本
    project = copy.deepcopy(spec["project"])
    stage = project.setdefault("stage", {})
    vs = stage.setdefault("variables", {})
    for k, v in ctx["stage_vars"].items():
        vs.setdefault(k, v)
    ls = stage.setdefault("lists", {})
    for k, v in ctx["stage_lists"].items():
        ls.setdefault(k, v)
    ss = stage.setdefault("scripts", [])

    # 帧驱动：只要有意图监听「帧」（timer/lives/tween/combo/dialogue…），
    # 就自动补一条绿旗循环广播 帧 —— 否则这些意图永远不动（死帽）
    def _listens_for(msg):
        for sc in scripts:
            if sc and isinstance(sc[0], dict):
                wr = sc[0].get("when_receive")
                if isinstance(wr, dict) and wr.get("message") == msg:
                    return True
        return False

    if _listens_for("帧"):
        ss.append([
            {"when_green_flag_clicked": None},
            {"forever": {"do": [
                {"broadcast": {"message": "帧"}},
                {"wait": {"secs": 0.04}},
            ]}},
        ])

    # 演示按键：spec 顶层 hotkeys: { "1": 事件名 } → when_key_pressed → broadcast
    for k, msg in (spec.get("hotkeys") or {}).items():
        ss.append([
            {"when_key_pressed": {"key": str(k)}},
            {"broadcast": {"message": str(msg)}},
        ])

    ss.extend(scripts)
    # 透传其它顶层声明（juice/animations/title_screen 等）
    for k, v in spec.items():
        if k not in ("project", "intents", "hotkeys"):
            project[k] = v
    # 留一个生成标记：流程检查器据此识别「来自意图编译」而非手搓
    project["_generated_by"] = "compile_intent.py"
    return {"project": project}


def main():
    ap = argparse.ArgumentParser(description="意图 → IR 编译器（逻辑层声明式展开）")
    ap.add_argument("input", nargs="?", help="意图 YAML 文件")
    ap.add_argument("-o", "--output", help="输出 IR 路径")
    ap.add_argument("--print", action="store_true", help="打印展开后的 IR 而不写文件")
    ap.add_argument("--list", action="store_true", help="列出所有意图原语")
    a = ap.parse_args()
    if a.list:
        print("可用意图原语（%d 个）：" % len(PRIMITIVES))
        for p in PRIMITIVES:
            print("  -", p)
        print("\n详细参数见 references/intent-patterns.md")
        return 0
    if not a.input:
        ap.error("需要输入意图 YAML 文件，或用 --list")
    with open(a.input, encoding="utf-8") as f:
        spec = yaml.safe_load(f)
    ir = compile_intents(spec)
    n_blocks = sum(len(s) for t in [ir["project"].get("stage") or {}] + (
        ir["project"].get("sprites") or []) for s in (t.get("scripts") or []))
    text = yaml.safe_dump(ir, allow_unicode=True, sort_keys=False, width=120)
    if a.print or not a.output:
        print(text)
    if a.output:
        d = os.path.dirname(os.path.abspath(a.output))
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(text)
        print("[生成] %s（%d 字节，%d 个顶层脚本步骤）" % (a.output, len(text), n_blocks),
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
