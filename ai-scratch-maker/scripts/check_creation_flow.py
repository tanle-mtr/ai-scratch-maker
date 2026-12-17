#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""创作流程合规检查：agent 是否按正确方式写作品？

背景：三个病根
  1. 从零手搓几千行 IR（card_game 4141 行 F 级）→ 烂代码的源头
  2. 写法每次都不一样 → 成功不可复制
  3. 不用声明式意图 → 重复劳动 + 易错

本工具检查一个 IR 是否走了正确流程，输出合规分：
  ✅ 从已验收骨架派生（或用了意图编译器）
  ✅ 用了声明式展开（juice/animations/tweens/camera/intents）
  ✅ 代码规模在可控范围（<500 行手写）
  ✅ 命名规范（无 v/c/i/tmp 单字母）
  ❌ 从零手搓大量积木 → 不给分

用法：
    python scripts/check_creation_flow.py examples/my_game.yaml
    python scripts/check_creation_flow.py examples/my_game.yaml --strict   # 不合规退出1
"""
import argparse
import hashlib
import json
import os
import re
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXAMPLES = os.path.join(ROOT, "examples")

# 声明式展开字段（用了 = 好）
DECLARATIVE_FIELDS = ("juice", "animations", "tweens", "camera", "title_screen",
                      "digit_display", "list_display", "intents")


def _defects(ir, raw):
    """检测流程缺陷。"""
    d = []
    # 1. 规模
    lines = raw.count("\n") + 1
    n_blocks = len(re.findall(r"^\s*- [a-z_]+:", raw, re.M))
    if lines > 1500:
        d.append({"level": "fatal", "item": "代码规模",
                  "detail": "%d 行（>1500）：一定是手搓，应该用意图编译或从骨架派生" % lines})
    elif lines > 500:
        d.append({"level": "warn", "item": "代码规模",
                  "detail": "%d 行（>500）：考虑把重复模式提取成意图" % lines})
    if n_blocks > 300:
        d.append({"level": "warn", "item": "积木数量",
                  "detail": "%d 个积木：检查是否有 ≥5 次重复模式可意图化" % n_blocks})

    # 2. 声明式使用
    used = [k for k in DECLARATIVE_FIELDS if k in (ir.get("project") or {}) or k in ir]
    # 意图编译器的产物带 _generated_by 标记，也算声明式流程
    if (ir.get("project") or {}).get("_generated_by") == "compile_intent.py":
        used.append("intents(compiled)")
    if not used:
        d.append({"level": "warn", "item": "声明式展开",
                  "detail": "没用任何声明式字段（juice/animations/intents 等），"
                            "表现与逻辑全靠手搓"})

    # 3. 骨架派生检测：与 examples/ 下的作品做积木签名重叠
    origin = _find_origin(ir, raw)
    if not origin:
        d.append({"level": "warn", "item": "骨架派生",
                  "detail": "未检测到与任何已验收骨架的显著重叠，可能是从零写的"})

    # 4. 命名（只看 IR 声明的变量名；不能用原始文本正则，否则会把 sprite 的 x/y 字段误判）
    var_names = []
    proj = ir.get("project") or {}
    for t in [proj.get("stage") or {}] + list(proj.get("sprites") or []):
        if isinstance(t, dict):
            vs = t.get("variables") or {}
            if isinstance(vs, dict):
                var_names.extend(vs.keys())
    bad = [v for v in var_names
           if isinstance(v, str) and len(v) == 1 and v.isalpha()]
    if bad:
        d.append({"level": "warn", "item": "变量命名",
                  "detail": "单字母变量 %s：改成有语义的中文名" % ", ".join(set(bad[:8]))})

    return d, used, origin, lines, n_blocks


def _find_origin(ir, raw):
    """与已验收示例比对积木名集合，找最相似的骨架。"""
    mine = set(re.findall(r"^\s*- ([a-z_]+):", raw, re.M))
    if not mine:
        return None
    best, best_score = None, 0
    for f in os.listdir(EXAMPLES):
        if not f.endswith((".yaml", ".json")) or f.startswith("_"):
            continue
        if os.path.abspath(os.path.join(EXAMPLES, f)) == os.path.abspath(ir.get("__path", "")):
            continue
        try:
            other = open(os.path.join(EXAMPLES, f), encoding="utf-8").read()
        except Exception:
            continue
        theirs = set(re.findall(r"^\s*- ([a-z_]+):", other, re.M))
        if not theirs:
            continue
        score = len(mine & theirs) / max(1, len(mine | theirs))
        if score > best_score:
            best, best_score = f, score
    return (best, round(best_score, 2)) if best_score >= 0.3 else None


def main():
    ap = argparse.ArgumentParser(description="创作流程合规检查")
    ap.add_argument("ir")
    ap.add_argument("--strict", action="store_true", help="不合规时退出 1")
    ap.add_argument("--json", help="输出 JSON")
    a = ap.parse_args()
    if not os.path.exists(a.ir):
        sys.stderr.write("[错误] 文件不存在: %s\n" % a.ir)
        return 2
    raw = open(a.ir, encoding="utf-8").read()
    ir = yaml.safe_load(raw)
    if not isinstance(ir, dict):
        sys.stderr.write("[错误] IR 不是对象\n")
        return 2
    ir["__path"] = os.path.abspath(a.ir)   # 供骨架比对时排除自身
    defects, used, origin, lines, n_blocks = _defects(ir, raw)
    fatal = sum(1 for d in defects if d["level"] == "fatal")
    warn = sum(1 for d in defects if d["level"] == "warn")
    score = 100 - fatal * 40 - warn * 10
    score = max(0, score)
    verdict = "合规" if score >= 80 else ("基本合规" if score >= 60 else "不合规")

    print("=" * 68)
    print("创作流程合规检查 · %s" % os.path.basename(a.ir))
    print("=" * 68)
    print("  流程分 %d/100 · %s" % (score, verdict))
    print("  规模: %d 行 / %d 积木" % (lines, n_blocks))
    print("  声明式字段: %s" % (", ".join(used) if used else "无"))
    print("  最接近骨架: %s（相似度 %.0f%%）" % (origin[0], origin[1] * 100)
          if origin else "  最接近骨架: 无")
    if defects:
        print("\n  发现问题:")
        for d in defects:
            print("    [%s] %s: %s" % (d["level"].upper(), d["item"], d["detail"]))
    print("\n  建议:")
    if fatal:
        print("    1. 停。这个 IR 不该手写。用 scripts/compile_intent.py 从意图编译。")
        print("    2. 或用 python scripts/match_scaffold.py '<需求>' 找骨架改。")
    elif warn:
        print("    1. 把重复积木提取成意图（见 references/intent-patterns.md）。")
        print("    2. 补 juice/animations 等声明式字段。")
    else:
        print("    流程规范，继续。")
    print("CREATION_FLOW_OK score=%d verdict=%s" % (score, verdict))

    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"score": score, "verdict": verdict, "defects": defects,
                       "declarative": used, "origin": origin,
                       "lines": lines, "blocks": n_blocks}, f,
                      ensure_ascii=False, indent=2)
    return 1 if (a.strict and score < 80) else 0


if __name__ == "__main__":
    sys.exit(main())
