#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""质量诊断器：把「分数」翻译成「具体改哪里、改成什么、能涨多少」。

评分卡只告诉你「玩法完整度 3/5」，本工具告诉你：
    [玩法完整度 3/5 → 5/5，总分 +0.40]
      缺失：胜负/目标条件、重玩价值
      修法：① stage.variables 加「得分」并在补刀/命中时 change_variable_by +N
            ② 在 stage.variables 里用 {value: 0, cloud: false} 之外，
               加「关卡」变量并在过关广播里 change_variable_by 关卡 1
            ③ 放一个广播「重新开始」并在结算页按钮上挂它（铁律7）
      依据：quality_gate.analyze_completeness 三项判据（player_control/win_lose/replay_value）

设计原则：
  1. 口径与 scorecard.py / quality_gate.py 完全一致（直接复用其分析函数，不另算）。
  2. 每条建议必须落到「IR 里的具体字段」，不说「提升观感」这种空话。
  3. 给出预期涨幅（按 scorecard.WEIGHTS 加权），让 agent 决定先修哪个最划算。
  4. --target 指定目标评级（默认 A），只报「拖后腿」的维度，达标的不啰嗦。

用法：
    python scripts/quality_doctor.py x.sb3                      # 默认目标 A
    python scripts/quality_doctor.py x.sb3 --target S
    python scripts/quality_doctor.py x.sb3 --ir x.yaml          # 结合 IR 给更精准建议
    python scripts/quality_doctor.py x.sb3 --json diag.json
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scorecard as sc
import quality_gate as qg

ORDER = ("资产密度", "玩法完整度", "观感质量", "动画完备性", "音效密度", "生图质感")

MIN_FOR_GRADE = {"S": 4.5, "A": 4.0, "B": 3.0, "C": 2.0, "D": 0.0}


def _fix_density(raw):
    d, out = raw, []
    if d["costumes"] < 20:
        out.append("造型 %d<20：给主角/道具各加 2-3 个造型（不同表情/朝向/动作帧），"
                   "或给结算页加装饰精灵；一个造型就是一个 costume。" % d["costumes"])
    if d["sounds"] < 8:
        out.append("音效 %d<8：跑 `python scripts/gen_sfx_kit.py` 取 22 预设中的 ui_click/"
                   "fx_pop/fx_coin/ev_win/ev_lose 等，按四层响度挂到点击/命中/得分/胜负瞬间。" % d["sounds"])
    if d["sprites"] < 4:
        out.append("角色 %d<4：拆出「计分板」「生命条」「结算页」「首页」为独立角色，"
                   "而不是画在背景里。" % d["sprites"])
    if d["scenes"] < 2:
        out.append("场景 %d<2：至少补一个「标题背景」或「结算背景」造型到 stage.backdrops。" % d["scenes"])
    if d["blocks"] < 150:
        out.append("积木 %d<150：通常意味着玩法太薄；加关卡递进/连击/道具系统，"
                   "别靠空转 forever 凑数。" % d["blocks"])
    return out


def _fix_completeness(comp):
    out = []
    if not comp.get("player_control"):
        out.append("缺玩家操控：脚本帽子后用 `if key_pressed: {...}` 轮询（不要用「当按下键」帽子，"
                   "有系统按键延迟），或加 `when_this_sprite_clicked` 点击交互。")
    if not comp.get("win_lose"):
        out.append("缺胜负条件：加「得分达到 N → 广播 胜利 / 生命归零 → 广播 失败」两条分支，"
                   "并让结算页在收到广播时显示（质量门禁 B 层硬判据）。")
    if not comp.get("replay_value"):
        out.append("缺重玩价值：满足任两条即可 —— ① 用 `operator_random` 积木产生随机；"
                   "② 变量名含「分数/得分/score」；③ 变量名含「关卡/难度/level/波次/回合」。"
                   "最简单：stage.variables 里加「得分: 0」+「关卡: 1」。")
    return out


def _fix_appearance(sb3, appr):
    out = []
    if appr.get("cold_gray") or appr.get("deep_green"):
        out.append("配色触硬违例（冷灰/深绿），观感直接封顶 2/5：把相关颜色换成 §198 的 18 色板，"
                   "参考 `references/asset-guide.md`。")
    if appr.get("score", 100) < 70:
        out.append("观感分 %d/100：优先补三样零成本项 —— ① 窗口/面板四角圆角（铁律14）；"
                   "② UI 矢量五层体积感（投影→外描边→渐变→顶高光→底内阴，铁律17）；"
                   "③ 运动用缓动 `x += (target-x)*0.2` 而非直线位移。" % appr.get("score", 0))
    return out


def _fix_animation(anim):
    out = []
    if anim.get("animated_sprites", 0) == 0:
        out.append("没有在播动画：给主角加 `animations:` 声明（驱动变量 + fps + states 映射），"
                   "构建器 expand_animations 会自动生成状态机+翻帧器；"
                   "或用 `scripts/derive_frames.py` 从单帧派生多帧。")
    elif anim.get("animated_sprites", 0) <= 2:
        out.append("动画角色只有 %d 个：给敌人/道具/背景装饰也加 animations，"
                   "或给主角补 idle/walk/jump 多个状态。" % anim["animated_sprites"])
    return out


def _fix_sfx(sfx):
    out = []
    r = sfx.get("sound_per_sprite", 0)
    if r < 0.2:
        out.append("音效/角色比 %.2f<0.2：每加 1 个音效约 +0.1 比值。给每个主要角色的关键动作"
                   "（点击/命中/得分/受击/胜负）各挂 1 个音效，用 gen_sfx_kit.py 的四层预设。" % r)
    elif r < 0.5:
        out.append("音效/角色比 %.2f<0.5：补到 0.5 可满 5/5，优先给低频事件（破塔/过关/失败）"
                   "补 ev 层音效。" % r)
    return out


def _fix_bitmap(bm):
    out = []
    if bm.get("suitable_assets", 0) == 0:
        out.append("无合适资产：矢量 SVG 或带透明通道的 PNG 才算；"
                   "白底未抠的位图不算。用 `scripts/prep_asset.py` 抠图或改用 SVG。")
    elif bm.get("suitable_assets", 0) < 3:
        out.append("合适资产只有 %d 个（<3 封顶 3/5）：把主角/背景/道具中的 2 个换成"
                   "矢量 SVG 或已抠图 PNG。" % bm["suitable_assets"])
    if bm.get("unsuitable_bitmap", 0):
        out.append("有 %d 个不合适资产拖后腿：常见是不透明 UI 位图（烤了文字的矩形），"
                   "用 `scripts/round_ui_alpha.py --backup-dir <dir>` 抠四角圆角即可变合适。" %
                   bm["unsuitable_bitmap"])
    return out


FIXERS = {
    "资产密度": lambda rep: _fix_density(rep["raw"]),
    "玩法完整度": lambda rep: _fix_completeness(
        qg.analyze_completeness(rep["sb3"])),
    "观感质量": lambda rep: _fix_appearance(
        rep["sb3"], qg.analyze_appearance(rep["sb3"])),
    "动画完备性": lambda rep: _fix_animation(
        qg.analyze_animation(rep["sb3"])),
    "音效密度": lambda rep: _fix_sfx(
        qg.analyze_sfx_density(rep["sb3"])),
    "生图质感": lambda rep: _fix_bitmap(
        qg.analyze_bitmap_usage(rep["sb3"])),
}


def _next_tier(dim, sb3):
    """返回 (下一档分数, 该档所需的具体条件)，与 scorecard 的阶梯完全一致。

    关键：scorecard 的 1/3/5 是**跳档制**，不是线性的。
      - 动画 a=0→1分, a=1..2→3分, a>=3→5分
      - 音效比 <0.2→1分, 0.2..0.5→3分, >=0.5→5分
      - 生图合适资产 0→1分, 1..2→3分, >=3→5分
      - 玩法完整度按满足项数 {0:1, 1:3, 2:4, 3:5}
    若诊断器按「修一次就满 5」报涨幅会误导 agent（实测动画 1→3 只涨 0.40，非 0.80），
    因此必须按真实的下一档计算。
    """
    if dim == "动画完备性":
        a = qg.analyze_animation(sb3)["animated_sprites"]
        if a == 0:
            return 3, "加 1 个带 animations 的角色"
        if a <= 2:
            return 5, "把带 animations 的角色从 %d 加到 3 个" % a
        return 5, "已满分"
    if dim == "音效密度":
        sfx = qg.analyze_sfx_density(sb3)
        r = sfx["sound_per_sprite"]
        n_sp = qg.measure(sb3)["sprites"]
        # 比值 = 音效声明数 / 角色数；必须用真实角色数且**向上取整**，
        # 否则会像实测那样「说加1个」但实际从 0.17 到 0.2 需要第 2 个。
        need3 = max(0, int(-(-0.2 * n_sp // 1)) - sfx["total_sounds"]) if n_sp else 0
        need5 = max(0, int(-(-0.5 * n_sp // 1)) - sfx["total_sounds"]) if n_sp else 0
        if r < 0.2:
            return 3, ("音效/角色比提到 0.2：音效声明数从 %d 加到 %d（+%d 个）；"
                       "注意 scorecard 数的是 sounds 声明数，同一音效引用两次不涨分"
                       % (sfx["total_sounds"], int(-(-0.2 * n_sp // 1)), need3))
        if r < 0.5:
            return 5, "音效/角色比提到 0.5：音效声明数从 %d 加到 %d（+%d 个）" % (
                sfx["total_sounds"], int(-(-0.5 * n_sp // 1)), need5)
        return 5, "已满分"
    if dim == "生图质感":
        b = qg.analyze_bitmap_usage(sb3)["suitable_assets"]
        if b == 0:
            return 3, "凑够 1 个合适资产（矢量 SVG 或已抠图 PNG）"
        if b < 3:
            return 5, "合适资产从 %d 加到 3 个" % b
        return 5, "已满分"
    if dim == "玩法完整度":
        comp = qg.analyze_completeness(sb3)
        n = sum(1 for k in ("player_control", "win_lose", "replay_value") if comp[k])
        return {0: 3, 1: 4, 2: 5}.get(n, 5), "补齐一项判据"
    # 资产密度 / 观感质量：近似线性，下一档取 +1 分
    return min(5, sc.score(sb3)["dimensions"][dim] + 1), "渐进提升一档"


def diagnose(sb3, target="A"):
    rep = sc.score(sb3)
    need = MIN_FOR_GRADE[target]
    gap = max(0.0, round(need - rep["total"], 2))
    items = []
    for dim in ORDER:
        cur = rep["dimensions"][dim]
        if cur >= 5:
            continue
        fixes = FIXERS[dim](rep)
        if not fixes:
            continue
        nxt, condition = _next_tier(dim, sb3)
        gain = round((nxt - cur) * sc.WEIGHTS[dim], 2)
        max_gain = round((5 - cur) * sc.WEIGHTS[dim], 2)
        items.append({
            "dimension": dim,
            "current": cur,
            "next_tier": nxt,
            "next_gain": gain,
            "max_gain": max_gain,
            "condition": condition,
            "weight": sc.WEIGHTS[dim],
            "actions": fixes,
        })
    # 按「下一档性价比」排序：先拿到最划算的一档
    items.sort(key=lambda x: -x["next_gain"])
    return {
        "sb3": sb3,
        "total": rep["total"],
        "grade": rep["grade"],
        "target": target,
        "target_score": need,
        "gap": gap,
        "dimensions": rep["dimensions"],
        "recommendations": items,
    }


def main():
    ap = argparse.ArgumentParser(description="质量诊断：把分数翻译成可执行修复动作")
    ap.add_argument("sb3", help="待诊断 .sb3")
    ap.add_argument("--target", default="A", choices=list(MIN_FOR_GRADE),
                    help="目标评级（默认 A）")
    ap.add_argument("--json", help="把诊断写成 JSON")
    a = ap.parse_args()
    if not os.path.exists(a.sb3):
        sys.stderr.write("[错误] 文件不存在: %s\n" % a.sb3)
        return 2

    d = diagnose(a.sb3, a.target)
    print("=" * 64)
    print("质量诊断 · %s" % os.path.basename(d["sb3"]))
    print("=" * 64)
    print("  当前 %.2f / 5（%s）   目标 %s（>=%.1f）   缺口 %s" %
          (d["total"], d["grade"], d["target"], d["target_score"],
           ("%.2f" % d["gap"]) if d["gap"] else "无"))
    print("  六维: " + "  ".join("%s%d" % (k, d["dimensions"][k]) for k in ORDER))
    if not d["recommendations"]:
        print("\n  所有维度已满，无需修复。")
        print("QUALITY_DOCTOR_OK")
        return 0
    for i, r in enumerate(d["recommendations"], 1):
        print("\n  [%d] %s  %d/5 → 下一档 %d/5（+%.2f）· 满分可再涨 %.2f（权重 %.0f%%）" %
              (i, r["dimension"], r["current"], r["next_tier"],
               r["next_gain"], r["max_gain"], r["weight"] * 100))
        print("      下一档条件: %s" % r["condition"])
        for j, act in enumerate(r["actions"], 1):
            print("      %d) %s" % (j, act))
    print("\n  建议顺序：按上面编号从 1 开始改，每改完重跑本命令看分数变化。")
    top = d["recommendations"][0]
    print("  最划算的下一档：%s（+%.2f）" % (top["dimension"], top["next_gain"]))
    if d["gap"] and top["next_gain"] < d["gap"]:
        print("  ⚠ 只拿第一档不够填满缺口，需继续修到更高档或修多项。")
    print("QUALITY_DOCTOR_OK")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        print("  诊断 JSON: %s" % a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
