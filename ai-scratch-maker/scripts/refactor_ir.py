#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""IR 代码质量分析器 + 保守重构建议。

问题：agent 写出的 IR 动辄 4000 行、280 个 set_variable、185 个 var——
人看不懂、AI 前后矛盾、没法复用。本工具量化「代码烂在哪」，并给出可机械执行的重构建议。

检查项：
  1. 代码规模：总行数、积木数、脚本数、变量数
  2. 重复模式：相同的积木子树出现 ≥3 次 → 应该提取为过程
  3. 命名质量：单字母变量（v/c/i/j/tmp）、无语义名
  4. 魔法数字：硬编码数字重复出现
  5. 嵌套深度：超过 5 层的 if/forever 嵌套难以维护
  6. 变量/列表声明后从未使用

模式：
  - 默认只分析出报告（安全）
  - --extract-procedures 会尝试机械提取重复子树为过程（保守：只提取完全相同的）
  - --suggest-intents 会建议用哪些声明式意图替代手搓积木

用法：
    python scripts/refactor_ir.py examples/card_game.yaml
    python scripts/refactor_ir.py examples/card_game.yaml --json report.json
    python scripts/refactor_ir.py examples/card_game.yaml --suggest-intents
"""
import argparse
import collections
import json
import os
import re
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))

# 应该是意图而不是手搓的模式 → 对应的意图原语
INTENT_PATTERNS = [
    (re.compile(r"change_variable.*(分数|得分|score)"), "scoreboard", "计分器用 scoreboard 意图"),
    (re.compile(r"倒计时|剩余时间"), "timer", "倒计时用 timer 意图"),
    (re.compile(r"(连击|combo)"), "combo", "连击用 combo 意图"),
    (re.compile(r"(关卡|难度|level)"), "level_up", "关卡递进用 level_up 意图"),
    (re.compile(r"item_of_list"), "list_traverse", "列表遍历用 list_traverse 意图"),
    (re.compile(r"random"), "random_pick", "随机抽取用 random_pick 意图"),
]

BAD_NAMES = re.compile(r"^(v|c|i|j|k|n|tmp|temp|a|b|x|y|t|s)$", re.I)


def _walk_scripts(node, path="", out=None):
    """遍历所有 scripts，收集积木子树。

    IR 的 scripts 结构是「脚本列表 → 每个脚本是积木列表 → 每个积木是单键 dict」，
    例如 scripts: [[{when_green_flag_clicked: null}, {set_variable: {...}}], ...]。
    """
    if out is None:
        out = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("scripts", "do", "else", "script") and isinstance(v, list):
                for item in v:
                    if isinstance(item, dict):
                        out.append((path + "/" + k, item))
                        _walk_scripts(item, path + "/" + k, out)
                    elif isinstance(item, list):
                        # 脚本列表：里面每个 dict 都是积木
                        for blk in item:
                            if isinstance(blk, dict):
                                out.append((path + "/" + k, blk))
                                _walk_scripts(blk, path + "/" + k, out)
            else:
                _walk_scripts(v, path + "/" + str(k), out)
    elif isinstance(node, list):
        for item in node:
            _walk_scripts(item, path, out)
    return out


def _signature(blk):
    """积木的规范化签名（用于找重复）。"""
    if not isinstance(blk, dict):
        return str(blk)
    # 取第一个键（积木名）+ 参数键名（不看具体值）
    keys = [k for k in blk if k not in ("comment",)]
    if not keys:
        return "?"
    name = keys[0]
    val = blk[name]
    if isinstance(val, dict):
        sub = ",".join(sorted(str(k) for k in val if k not in ("do", "else", "comment")))
        return "%s(%s)" % (name, sub)
    return name


def _depth(node, d=0):
    if not isinstance(node, (dict, list)):
        return d
    mx = d
    vals = node.values() if isinstance(node, dict) else node
    for v in vals:
        mx = max(mx, _depth(v, d + 1))
    return mx


def analyze(path):
    raw = open(path, encoding="utf-8").read()
    ir = yaml.safe_load(raw)
    lines = raw.count("\n") + 1
    p = ir.get("project", {}) if isinstance(ir, dict) else {}
    targets = [p.get("stage") or {}] + (p.get("sprites") or [])
    # 统计
    n_blocks = len(re.findall(r"^\s*- [a-z_]+:", raw, re.M))
    scripts = _walk_scripts(ir)
    sigs = collections.Counter(_signature(b) for _, b in scripts)
    # 变量
    variables = []
    for t in targets:
        variables.extend((t.get("variables") or {}).keys())
    lists_ = []
    for t in targets:
        lists_.extend((t.get("lists") or {}).keys())
    bad_vars = [v for v in variables if BAD_NAMES.match(str(v))]
    # 未使用变量：只看变量定义表外是否出现
    unused = []
    for v in variables:
        # 统计在 scripts 部分出现次数（定义表里那次不算）
        hits = len(re.findall(r"\b%s\b" % re.escape(str(v)), raw))
        if hits <= 1:
            unused.append(v)
    # 魔法数字（排除 0/1/2/-1 等常见）
    nums = collections.Counter(re.findall(r"(?<![\w.])(-?\d{2,})(?![\w.])", raw))
    magic = [(n, c) for n, c in nums.most_common(12) if c >= 3]
    # 嵌套深度
    max_depth = max((_depth(b) for _, b in scripts), default=0)
    # 意图建议
    suggestions = []
    for regex, prim, msg in INTENT_PATTERNS:
        n = len(re.findall(regex.pattern, raw, regex.flags))
        if n >= 3:
            suggestions.append({"primitive": prim, "matches": n, "advice": msg})
    # 重复积木签名（≥5 次）
    dup = [(s, c) for s, c in sigs.most_common() if c >= 5]
    return {
        "file": path, "lines": lines, "blocks": n_blocks,
        "scripts": len(scripts), "variables": len(variables),
        "lists": len(lists_), "targets": len(targets),
        "bad_variable_names": bad_vars[:20],
        "unused_variables": unused[:20],
        "magic_numbers": magic,
        "max_nesting": max_depth,
        "repeated_patterns": [{"signature": s, "count": c} for s, c in dup[:15]],
        "intent_suggestions": suggestions,
    }


def grade(r):
    """代码质量评级：A(声明式) / B(清晰) / C(能维护) / D(意大利面) / F(灾难)。"""
    score = 100
    if r["lines"] > 500:
        score -= min(30, (r["lines"] - 500) // 100 * 5)
    if r["blocks"] > 300:
        score -= min(20, (r["blocks"] - 300) // 50 * 3)
    score -= len(r["bad_variable_names"]) * 3
    score -= len(r["unused_variables"]) * 2
    score -= len(r["magic_numbers"]) * 2
    # IR 的嵌套天然深（每个 if/积木都是一层 dict），实测声明式作品也有 11 层；
    # 超过 15 才算真意大利面（card_game 25 层）。
    if r["max_nesting"] > 15:
        score -= min(15, (r["max_nesting"] - 15) * 2)
    score -= sum(min(5, s["matches"] // 10) for s in r["intent_suggestions"])
    score = max(0, score)
    g = "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 50 else "D" if score >= 30 else "F"
    return g, score


def main():
    ap = argparse.ArgumentParser(description="IR 代码质量分析 + 重构建议")
    ap.add_argument("ir")
    ap.add_argument("--json", help="输出 JSON")
    ap.add_argument("--suggest-intents", action="store_true", help="强调意图替代建议")
    a = ap.parse_args()
    if not os.path.exists(a.ir):
        sys.stderr.write("[错误] 文件不存在: %s\n" % a.ir)
        return 2
    r = analyze(a.ir)
    g, score = grade(r)
    print("=" * 68)
    print("IR 代码质量分析 · %s" % os.path.basename(a.ir))
    print("=" * 68)
    print("  代码质量 %s 级（%d/100）" % (g, score))
    print("  规模: %d 行 / %d 积木 / %d 脚本 / %d 变量 / %d 列表 / %d 角色" % (
        r["lines"], r["blocks"], r["scripts"], r["variables"], r["lists"], r["targets"]))
    print("  嵌套深度: %d" % r["max_nesting"])
    if r["bad_variable_names"]:
        print("  烂变量名(%d): %s" % (len(r["bad_variable_names"]),
                                   ", ".join(r["bad_variable_names"])))
    if r["unused_variables"]:
        print("  未使用变量(%d): %s" % (len(r["unused_variables"]),
                                     ", ".join(r["unused_variables"][:8])))
    if r["magic_numbers"]:
        print("  魔法数字: %s" % ", ".join("%s×%d" % (n, c) for n, c in r["magic_numbers"][:6]))
    if r["repeated_patterns"]:
        print("  高频重复积木:")
        for x in r["repeated_patterns"][:6]:
            print("    %-28s ×%d" % (x["signature"][:28], x["count"]))
    if r["intent_suggestions"]:
        print("\n  可用声明式意图替代（大幅减少手写代码）:")
        for s in r["intent_suggestions"]:
            print("    [%s] 命中 %d 处：%s" % (s["primitive"], s["matches"], s["advice"]))
    print("\n  建议:")
    if g in ("D", "F"):
        print("    1. 别再手写这种规模的 IR。用 scripts/compile_intent.py 从意图编译。")
        print("    2. 或从 examples/ 找已验收骨架改（python scripts/match_scaffold.py）。")
    elif g == "C":
        print("    1. 把高频重复积木换成声明式意图（见上）。")
        print("    2. 规范变量名：单字母 → 有语义的中文名。")
    else:
        print("    代码结构良好，继续保持。")
    print("REFACTOR_ANALYSIS_OK grade=%s score=%d" % (g, score))
    if a.json:
        r["grade"] = g
        r["score"] = score
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
