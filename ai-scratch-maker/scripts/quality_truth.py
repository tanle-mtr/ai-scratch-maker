#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""真实质量审计：拆穿「刷指标」，输出纸面分 vs 真实分。

背景（为什么必须有这个工具）：
  scorecard 数的是**静态代理指标**——造型个数、有没有 sounds 声明、变量名含不含
  「得分」、有没有 animations 结构。这些全部可以靠最小成本刷满：
    · 复制同一个 svg 三次 → 造型数 +3，动画分 1→5
    · 加一个从没被脚本读写的「得分」变量 → 玩法完整度 +1
    · 挂两个从不 play 的音效 → 音效密度涨
  结果就是「S 级作品」打开一看是白圆点 + 色块 —— 用户说的「质量极低」。

本工具从三个独立角度交叉验证，把注水的部分扣掉：
  1. 静态反注水：重复造型 / 未引用变量 / 沉默音效 / 死动画
  2. 视觉审计（audit_assets.py）：占位素材占比
  3. 运行时探针（runtime_probe.mjs，可选）：真跑 N 帧看变量/造型/音效是否真的变化

输出：
  纸面分（scorecard） vs 真实分（扣掉注水） vs 差距
  每条扣分都给出**具体证据**和**修复动作**

用法：
    python scripts/quality_truth.py x.sb3
    python scripts/quality_truth.py x.sb3 --no-probe      # 跳过运行时探针（快）
    python scripts/quality_truth.py x.sb3 --target A --json out.json
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scorecard as sc
import audit_assets as aa


def load_structure(sb3):
    """读 project.json + 素材 bytes，返回反注水所需的结构。"""
    with __import__("zipfile").ZipFile(sb3) as z:
        pj = json.loads(z.read("project.json"))
        blobs = {}
        for n in z.namelist():
            if n.lower().endswith((".svg", ".png", ".wav", ".mp3")):
                blobs[n] = z.read(n)
    return pj, blobs


def _all_blocks(pj):
    out = []
    for t in pj.get("targets", []):
        for b in (t.get("blocks") or {}).values():
            out.append(b)
    return out


def _opcode_stats(blocks):
    ops = [b.get("opcode", "") for b in blocks]
    return {
        "play_sound": sum(1 for o in ops if o in ("sound_play", "sound_playuntildone")),
        "switch_costume": sum(1 for o in ops if o in (
            "looks_switchcostumeto", "looks_nextcostume")),
        "var_read": sum(1 for o in ops if o == "data_variable"),
        "var_write": sum(1 for o in ops if o in (
            "data_setvariableto", "data_changevariableby")),
        "broadcast": sum(1 for o in ops if o.startswith("event_broadcast")),
        "random": sum(1 for o in ops if o == "operator_random"),
    }


def static_anti_inflation(sb3):
    """静态反注水，返回 (issues, deductions)。"""
    pj, blobs = load_structure(sb3)
    blocks = _all_blocks(pj)
    stats = _opcode_stats(blocks)
    issues = []

    # 1. 重复造型：同一内容的 md5 出现多次 → 造型数注水
    for t in pj.get("targets", []):
        cs = t.get("costumes", [])
        hashes = []
        for c in cs:
            md5 = c.get("md5ext") or c.get("assetId") or ""
            data = blobs.get(md5)
            hashes.append(hashlib.md5(data).hexdigest() if data else str(md5))
        dup = len(hashes) - len(set(hashes))
        # 只有「大量复制占多数」才算注水（如 20 个副本 / 21 造型 = 0.95）。
        # 真作品会有少量同帧（hold frame / 暂停帧）：Cyberpunk Ninja 的 26 个角色都有
        # 重复造型，占比 0.01~0.53 —— 这是合法动画手法，不能当注水扣分。
        if dup >= 2 and dup / max(1, len(hashes)) >= 0.5 and len(hashes) <= 50:
            issues.append({
                "type": "duplicate_costumes", "severity": "high",
                "evidence": "%s 有 %d 个重复造型（内容完全相同）" % (t.get("name"), dup),
                "fix": "换成真正不同的造型（不同表情/动作帧），别复制同一张图凑数",
            })

    # 2. 沉默音效：声明了音效但全工程没有 play_sound 积木
    sound_names = []
    for t in pj.get("targets", []):
        for s in t.get("sounds", []):
            sound_names.append(s.get("name"))
    if sound_names and stats["play_sound"] == 0:
        issues.append({
            "type": "silent_sounds", "severity": "high",
            "evidence": "声明 %d 个音效，但全工程 0 个 play_sound 积木" % len(sound_names),
            "fix": "在关键动作（点击/命中/得分/胜负）挂 play_sound 积木，否则音效密度是虚的",
        })

    # 3. 死动画：有 animations 结构（多个造型）但没有切造型积木
    multi = [t for t in pj.get("targets", [])
             if len(t.get("costumes", [])) >= 2 and not t.get("isStage")]
    if multi and stats["switch_costume"] == 0:
        issues.append({
            "type": "dead_animation", "severity": "high",
            "evidence": "%d 个角色有多造型，但全工程 0 个切造型积木" % len(multi),
            "fix": "用 animations: 声明驱动变量，或手动加 looks_switchcostumeto，否则动画分是虚的",
        })

    # 4. 僵尸变量：声明了但未被任何积木引用
    txt = json.dumps(pj, ensure_ascii=False)
    zombies = []
    for t in pj.get("targets", []):
        for vid, v in (t.get("variables") or {}).items():
            nm = v[0]
            refs = txt.count('"%s"' % nm)
            if refs <= 1:  # 只在变量声明表里出现
                zombies.append(nm)
    if zombies:
        issues.append({
            "type": "zombie_variables", "severity": "medium",
            "evidence": "%d 个变量从未被积木读写：%s" % (
                len(zombies), ", ".join(zombies[:6])),
            "fix": "删掉无用变量，或把它们真正接进计分/胜负逻辑（玩法完整度靠真实逻辑，不靠变量名）",
        })

    # 5. 玩法注水：变量名含「得分」但没有任何写入积木
    score_vars = [n for n in zombies if any(k in str(n) for k in ("得分", "分数", "score"))]
    if score_vars:
        issues.append({
            "type": "fake_score", "severity": "high",
            "evidence": "变量名含「得分」但从不写入：%s" % ", ".join(score_vars[:4]),
            "fix": "在命中/过关事件里加 change_variable_by 真正改这个变量",
        })

    # 扣分：high -0.5，medium -0.2。重复造型按**比例**额外扣（刷得越狠扣越多）。
    # 设计原则：刷分必须不划算。刷 20 个重复造型省下的 20 分钟，换来 -1.0 分，
    # 远不如老老实实做 3 个真造型（-0）。
    deduction = sum(0.5 if i["severity"] == "high" else 0.2 for i in issues)
    for i in issues:
        if i["type"] == "duplicate_costumes":
            # 从证据文字里抽出重复个数：刷 20 个扣满 1.0
            import re as _re
            m = _re.search(r"(\d+)\s*个重复", i["evidence"])
            if m:
                deduction += min(1.0, int(m.group(1)) * 0.05)
    return {"issues": issues, "deduction": min(3.0, deduction), "opcode_stats": stats}


def run_probe(sb3, frames=120):
    """调用 runtime_probe.mjs 拿运行时真相，失败时返回 None。"""
    script = os.path.join(HERE, "runtime_probe.mjs")
    if not os.path.exists(script):
        return None
    tmp = os.path.join(os.environ.get("TEMP", "/tmp"), "_truth_probe.json")
    try:
        try:
            os.remove(tmp)
        except OSError:
            pass
        r = subprocess.run(["node", script, sb3, "--frames", str(frames), "--json", tmp],
                           capture_output=True, text=True, timeout=180)
        if r.returncode == 0 and os.path.exists(tmp):
            with open(tmp, encoding="utf-8") as f:
                return json.load(f)
        return {"skipped": True, "reason": (r.stderr or r.stdout or "probe failed")[:200]}
    except Exception as e:
        return {"skipped": True, "reason": str(e)[:200]}


def verify(sb3, use_probe=True, frames=120):
    paper = sc.score(sb3)
    anti = static_anti_inflation(sb3)
    vis = aa.audit(sb3)
    probe = run_probe(sb3, frames) if use_probe else None

    deduction = anti["deduction"]
    # 视觉占位惩罚：占位素材占比 × 1.0（最多扣 1.5）
    ph_ratio = len(vis["placeholders"]) / max(1, vis["total_assets"])
    vis_deduction = min(1.5, ph_ratio * 1.5)
    deduction += vis_deduction

    # 运行时惩罚：真跑后没有任何变化 = 作品是死的
    run_deduction = 0
    if probe and not probe.get("skipped") and probe.get("silent"):
        deduction += 0.8
        run_deduction = 0.8

    # 扣分上限按纸面分比例：最多扣掉纸面分的 40%（低分作品不该被扣成 0，
    # 高分作品刷分仍会被扣到 C/D）。例：纸面 4.8 最多扣 1.92 → 2.88(C)；
    # 纸面 1.5 最多扣 0.6 → 0.9（仍保留可比较性）。
    cap = paper["total"] * 0.4
    raw_deduction = deduction
    deduction = min(deduction, cap)
    scale = (deduction / raw_deduction) if raw_deduction > 0 else 1
    true_score = max(0.0, round(paper["total"] - deduction, 2))
    true_grade = ("S" if true_score >= 4.5 else "A" if true_score >= 4 else
                  "B" if true_score >= 3 else "C" if true_score >= 2 else "D")

    # 组装额外问题
    issues = list(anti["issues"])
    if vis_deduction > 0.05:
        issues.append({
            "type": "placeholder_assets", "severity": "high",
            "evidence": "视觉审计 %d/%d 个素材是占位（视觉分 %.1f/10）" % (
                len(vis["placeholders"]), vis["total_assets"], vis["visual_score"]),
            "fix": "用 ImageGen 高质量生图并 prep_asset 抠图；或手写有渐变+阴影+描边的矢量，"
                   "别用纯色圆点/矩形",
        })
    if run_deduction:
        issues.append({
            "type": "silent_runtime", "severity": "high",
            "evidence": "真跑 %d 帧后变量/造型/音效/角色位置全无变化" % frames,
            "fix": "确认作品能被玩家启动（开始按钮/绿旗），主循环是否真的在跑",
        })

    return {
        "sb3": sb3,
        "paper": {"total": paper["total"], "grade": paper["grade"],
                  "dimensions": paper["dimensions"]},
        "truth": {"total": true_score, "grade": true_grade},
        "gap": round(paper["total"] - true_score, 2),
        "deduction_breakdown": {
            "static": round(anti["deduction"] * scale, 2),
            "visual": round(vis_deduction * scale, 2),
            "runtime": round(run_deduction * scale, 2),
            "cap": round(cap, 2),
        },
        "issues": issues,
        "opcode_stats": anti["opcode_stats"],
        "visual": {"score": vis["visual_score"], "placeholders": len(vis["placeholders"]),
                   "total": vis["total_assets"]},
        "probe": probe,
    }


def main():
    ap = argparse.ArgumentParser(description="真实质量审计：纸面分 vs 真实分")
    ap.add_argument("sb3")
    ap.add_argument("--no-probe", action="store_true", help="跳过运行时探针（更快）")
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--json", help="输出 JSON")
    a = ap.parse_args()
    if not os.path.exists(a.sb3):
        sys.stderr.write("[错误] 文件不存在: %s\n" % a.sb3)
        return 2

    r = verify(a.sb3, not a.no_probe, a.frames)
    print("=" * 68)
    print("真实质量审计 · %s" % os.path.basename(a.sb3))
    print("=" * 68)
    print("  纸面分  %.2f / 5  (%s)   ← scorecard" % (r["paper"]["total"], r["paper"]["grade"]))
    print("  真实分  %.2f / 5  (%s)   ← 扣掉注水" % (r["truth"]["total"], r["truth"]["grade"]))
    print("  差距    %.2f 分" % r["gap"])
    b = r["deduction_breakdown"]
    print("  扣分构成: 静态 %.2f + 视觉 %.2f + 运行时 %.2f" %
          (b["static"], b["visual"], b["runtime"]))
    print("  视觉分  %.1f / 10（占位素材 %d/%d）" %
          (r["visual"]["score"], r["visual"]["placeholders"], r["visual"]["total"]))
    p = r["probe"]
    if p and not p.get("skipped"):
        print("  真跑 %d 帧: 变量变化 %d 种 / 造型切换 %d 角色 / 音效 %d 种 / 移动 %d 角色" % (
            p.get("frames", 0), len(p.get("variable_changes", {})),
            len(p.get("costume_switches", {})), len(p.get("sound_plays", {})),
            len(p.get("sprite_moves", {}))))
    elif p and p.get("skipped"):
        print("  运行时探针跳过: %s" % p["reason"][:60])

    if r["issues"]:
        print("\n  发现 %d 个质量问题:" % len(r["issues"]))
        for i, x in enumerate(r["issues"], 1):
            print("\n  [%d] %s  (%s)" % (i, x["type"], x["severity"]))
            print("      证据: %s" % x["evidence"])
            print("      修法: %s" % x["fix"])
    else:
        print("\n  未发现明显注水，纸面分可信。")
    verdict = "可信" if r["gap"] < 0.3 else ("注水" if r["gap"] < 1.0 else "严重注水")
    print("\n  结论: %s（纸面 %s → 真实 %s）" % (verdict, r["paper"]["grade"], r["truth"]["grade"]))
    print("QUALITY_TRUTH_OK")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
