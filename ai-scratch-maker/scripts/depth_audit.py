#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""结构深度审计：和 GitHub 高质量作品（Cyberpunk Ninja，90 角色 / 24k 块）对标后定的「深度」指标。

scorecard 量的是「有没有」（造型数/音效数），所有 S 级作品都饱和在 4.7~4.8，分不出
「模板小游戏」和「真·大作」。本工具量**架构深度**，这才是我们和 GitHub 标杆的差距所在：

  1. 过程化    procedures_definition / procedures_call  — 自定义块复用（标杆 327 定义 / 839 调用）
  2. 数据驱动  非空列表总条目                          — 关卡/对象/对白表（标杆 38 张表，最大 1605 条）
  3. 广播架构  广播名数量 + 单条广播最大订阅者数        — tick 引擎扇出（标杆 t_draw 60 订阅）
  4. 动画帧    造型总数 / 单角色最大帧数                 — 逐帧动画规模（标杆 2863 / 660）
  5. 音效音乐  声音总数                                 — 标杆 123（含 28 轨音乐）
  6. 状态规模  舞台全局变量数                            — 标杆 244（+98 列表）

用法：
    python scripts/depth_audit.py x.sb3 [--json out.json]
"""
import argparse
import collections
import json
import os
import sys
import zipfile

# 标杆（Cyberpunk Ninja）实测值，仅用于在报告里对比展示
BENCH = {
    "procedures": 327, "proc_calls": 839, "table_cells": 8000,
    "broadcast_names": 128, "max_fanout": 60,
    "costumes": 2863, "max_frames": 660, "sounds": 123, "vars": 244,
}


def _load(sb3):
    z = zipfile.ZipFile(sb3)
    d = json.loads(z.read("project.json"))
    return d


def audit(sb3):
    d = _load(sb3)
    tgt = d.get("targets", [])
    ops = collections.Counter()
    recv = collections.Counter()
    blocks_total = 0
    for t in tgt:
        for b in (t.get("blocks") or {}).values():
            if not isinstance(b, dict):
                continue
            blocks_total += 1
            op = b.get("opcode", "")
            ops[op] += 1
            if op == "event_whenbroadcastreceived":
                nm = (b.get("fields", {}).get("BROADCAST_OPTION") or [None])[0]
                recv[str(nm)] += 1

    stage = next((t for t in tgt if t.get("isStage")), {}) or {}
    lists = stage.get("lists") or {}
    cells = 0
    nonempty = 0
    biggest = 0
    for v in lists.values():
        if len(v) > 1 and isinstance(v[1], list):
            n = len(v[1])
            cells += n
            if n > 0:
                nonempty += 1
                biggest = max(biggest, n)

    costumes = sum(len(t.get("costumes") or []) for t in tgt)
    max_frames = max((len(t.get("costumes") or []) for t in tgt), default=0)
    sounds = sum(len(t.get("sounds") or []) for t in tgt)
    vars_n = len(stage.get("variables") or {})

    proc_defs = ops.get("procedures_definition", 0)
    proc_calls = ops.get("procedures_call", 0)
    bnames = len(recv)
    fanout = max(recv.values()) if recv else 0

    # ---- 打分（每维 0 满分，阈值参照标杆的对数尺度）----
    def band(v, hi, mid, lo):
        if v >= hi:
            return 1.0
        if v >= mid:
            return 0.6
        if v >= lo:
            return 0.25
        return 0.0

    s_proc = band(proc_defs, 20, 5, 1) * 25
    s_data = band(cells, 200, 50, 5) * 25
    s_bcast = band(fanout, 10, 4, 2) * 15
    s_anim = band(costumes, 200, 50, 20) * 15
    s_sound = band(sounds, 30, 10, 5) * 10
    s_state = band(vars_n, 60, 20, 8) * 10
    score = round(s_proc + s_data + s_bcast + s_anim + s_sound + s_state)

    grade = "A" if score >= 70 else "B" if score >= 50 else "C" if score >= 30 else "D"
    return {
        "sb3": sb3, "targets": len(tgt), "blocks": blocks_total,
        "procedures": proc_defs, "proc_calls": proc_calls,
        "table_cells": cells, "lists": len(lists), "nonempty_lists": nonempty,
        "biggest_list": biggest,
        "broadcast_names": bnames, "max_fanout": fanout,
        "costumes": costumes, "max_frames": max_frames, "sounds": sounds,
        "vars": vars_n, "opcode_kinds": len(ops),
        "score": score, "grade": grade,
        "parts": {"proc": round(s_proc, 1), "data": round(s_data, 1),
                  "bcast": round(s_bcast, 1), "anim": round(s_anim, 1),
                  "sound": round(s_sound, 1), "state": round(s_state, 1)},
    }


def main():
    ap = argparse.ArgumentParser(description="结构深度审计（对标 GitHub 高质量作品）")
    ap.add_argument("sb3")
    ap.add_argument("--json")
    a = ap.parse_args()
    if not os.path.exists(a.sb3):
        sys.stderr.write("[错误] 文件不存在: %s\n" % a.sb3)
        return 2
    r = audit(a.sb3)
    print("=" * 68)
    print("结构深度审计 · %s" % os.path.basename(a.sb3))
    print("=" * 68)
    print("  深度分 %d/100 · %s 级" % (r["score"], r["grade"]))
    print("  %-12s %10s %10s" % ("", "本作", "标杆CN"))
    print("  %-12s %10d %10d" % ("过程定义", r["procedures"], BENCH["procedures"]))
    print("  %-12s %10d %10d" % ("过程调用", r["proc_calls"], BENCH["proc_calls"]))
    print("  %-12s %10d %10d" % ("数据表条目", r["table_cells"], BENCH["table_cells"]))
    print("  %-12s %10d %10d" % ("广播名/扇出", r["max_fanout"], BENCH["max_fanout"]))
    print("  %-12s %10d %10d" % ("造型总数", r["costumes"], BENCH["costumes"]))
    print("  %-12s %10d %10d" % ("声音总数", r["sounds"], BENCH["sounds"]))
    print("  %-12s %10d %10d" % ("全局变量", r["vars"], BENCH["vars"]))
    print("  分项: %s" % r["parts"])
    print("DEPTH_AUDIT_OK score=%d grade=%s" % (r["score"], r["grade"]))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
