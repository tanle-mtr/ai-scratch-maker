#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""需求 → 骨架匹配器：从已验收作品里推荐最适合抄的模板。

解决 agent 创作的第一个断点：「从 30+ 示例里挑哪个抄」。
不是语义模糊匹配，而是**显式特征表 × 需求关键词打分**，结果可解释、可复现。

每条候选声明：
  - keywords：命中的需求关键词（中文为主，含少量英文）
  - mechanics：这个骨架已经实现的机制（写进 IR 能直接复用的部分）
  - quality：该作品 scorecard 评级（抄它 = 质量起点）
  - difficulty：改造难度（low=换皮即可 / mid=调机制 / high=大改）
  - gaps：这个骨架缺什么（agent 需要补的质量维度）

用法：
    python scripts/match_scaffold.py "做一个打地鼠游戏，要有连击和倒计时"
    python scripts/match_scaffold.py "平台跳跃，60帧，蘑菇怪" --top 3
    python scripts/match_scaffold.py "塔防游戏" --json
"""
import argparse
import json
import os
import sys

# 特征表：来源为 42 册手册里已验收的示例作品（全部通过八层+深网+门禁）
CATALOG = [
    {
        "slug": "fruit_basket", "genre": "接物/收集", "quality": "S", "difficulty": "low",
        "keywords": ["接", "收集", "掉落", "篮子", "水果", "计分", "生命", "伸手接", "catch"],
        "mechanics": ["计分+生命+关卡递进", "首页+结算页+重开按钮", "四层音效", "手感 juice"],
        "gaps": [],
        "note": "脚手架 catch 的源模板；换皮成本最低，S 级起点。"
    },
    {
        "slug": "platformer", "genre": "平台跳跃", "quality": "A", "difficulty": "mid",
        "keywords": ["跳", "平台", "横版", "马里奥", "跑酷", "物理", "重力", "土狼时间", "二段跳"],
        "mechanics": ["物理积分+重力", "土狼时间+跳跃缓冲+可变跳", "挤压拉伸+震屏+相机跟随", "帧动画四帧"],
        "gaps": ["音效密度", "生图质感"],
        "note": "脚手架 platformer 的源模板；手感层最全，但音效/美术要补。"
    },
    {
        "slug": "whack_a_mole", "genre": "点击/打地鼠", "quality": "A", "difficulty": "low",
        "keywords": ["打地鼠", "点击", "敲", "锤", "冒头", "连击", "限时", "whack"],
        "mechanics": ["多点位随机出现", "连击+倒计时", "命中顿帧+震屏+粒子", "结算重玩"],
        "gaps": [],
        "note": "脚手架 whack 的源模板；动作/计时类最佳起点，门禁 9/9。"
    },
    {
        "slug": "music_band", "genre": "音乐/编曲", "quality": "A", "difficulty": "mid",
        "keywords": ["音乐", "乐器", "编曲", "弹奏", "钢琴", "简谱", "音符", "节奏", "乐队"],
        "mechanics": ["简谱转乐器演奏", "多声部=多角色", "随机换乐器", "得分+运势随机"],
        "gaps": ["动画完备性", "资产密度"],
        "note": "脚手架 music 的源模板；音乐扩展能力，注意无头 VM 需 AudioContext 桩。"
    },
    {
        "slug": "story", "genre": "分支叙事", "quality": "A", "difficulty": "low",
        "keywords": ["剧情", "故事", "叙事", "分支", "选项", "结局", "对话", "互动小说", "冒险"],
        "mechanics": ["点击选项推进", "多结局", "自制聊天框", "得分+运势随机"],
        "gaps": ["动画完备性", "资产密度"],
        "note": "脚手架 story 的源模板；叙事类最佳起点。"
    },
    {
        "slug": "quiz", "genre": "答题/测验", "quality": "A", "difficulty": "low",
        "keywords": ["答题", "测验", "选择题", "问答", "考试", "题目", " quiz", "知识"],
        "mechanics": ["题卡+选项按钮+反馈", "pressed 渐变反转造型", "四题递进+结算"],
        "gaps": [],
        "note": "全矢量化 A 4.45；教育课件类起点。"
    },
    {
        "slug": "match3", "genre": "消除/三消", "quality": "A", "difficulty": "high",
        "keywords": ["三消", "消除", "匹配", "宝石", "方块", "连消", "match"],
        "mechanics": ["网格匹配判定", "特效精灵+连击", "交换/下落动画"],
        "gaps": [],
        "note": "网格类逻辑最复杂，改造难度高。"
    },
    {
        "slug": "rps", "genre": "猜拳/对战", "quality": "A", "difficulty": "low",
        "keywords": ["石头剪刀布", "猜拳", "对战", "回合制", "随机对手", "rps"],
        "mechanics": ["三局两胜", "随机出拳", "计分+结算"],
        "gaps": [],
        "note": "回合制对战最简骨架。"
    },
    {
        "slug": "tower-defense", "genre": "塔防", "quality": "B", "difficulty": "high",
        "keywords": ["塔防", "防御", "敌人", "路径", "炮塔", "波次", "td"],
        "mechanics": ["敌人沿路径移动", "炮塔索敌+子弹", "生命/金钱/波次"],
        "gaps": ["观感质量", "音效密度", "动画完备性"],
        "note": "逻辑完整但质量分偏低，需按 quality_doctor 补齐。"
    },
    {
        "slug": "strategy_replicas", "genre": "MOBA/策略复刻", "quality": "A", "difficulty": "high",
        "keywords": ["王者", "英雄联盟", "三国杀", "金铲铲", "MOBA", "策略", "复刻", "卡牌对战"],
        "mechanics": ["四模式单引擎", "优先级表+概率表", "统一得分", "11 音效"],
        "gaps": [],
        "note": "986 块密集逻辑体；适合多模式复刻。"
    },
    {
        "slug": "turbowarp_ext", "genre": "TurboWarp 扩展", "quality": "—", "difficulty": "mid",
        "keywords": ["60帧", "加速模式", "无限克隆", "自定义扩展", "turbowarp", "宽屏", "自定义舞台"],
        "mechanics": ["_twconfig_ 项目配置", "自定义扩展 JS 内嵌", "云变量"],
        "gaps": ["需 TurboWarp 打开", "无头 VM 无法校验 L4"],
        "note": "第四十二册；只在用户明确要 TurboWarp 能力时推荐。"
    },
]

GRADE_SCORE = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1, "—": 2}


def match(query, top=3):
    q = query.lower()
    scored = []
    for c in CATALOG:
        hits = [k for k in c["keywords"] if k.lower() in q]
        if not hits:
            continue
        # 命中关键词越多越好；质量起点高加分；改造难度低加分
        score = len(hits) * 10 + GRADE_SCORE[c["quality"]] * 2
        score += {"low": 4, "mid": 2, "high": 0}[c["difficulty"]]
        scored.append((score, hits, c))
    scored.sort(key=lambda x: -x[0])
    return scored[:top]


def main():
    ap = argparse.ArgumentParser(description="需求 → 已验收骨架推荐")
    ap.add_argument("query", help="一句话需求描述")
    ap.add_argument("--top", type=int, default=3, help="推荐前 N 个（默认 3）")
    ap.add_argument("--json", help="结果写成 JSON")
    a = ap.parse_args()

    results = match(a.query, a.top)
    print("=" * 64)
    print("需求: %s" % a.query)
    print("=" * 64)
    if not results:
        print("  没匹配到现成骨架。建议：从最相近题材的 TODO 清单里选，")
        print("  或先用 `python scripts/new_project.py --list` 看 5 个通用脚手架。")
        print("MATCH_SCAFFOLD_OK")
        return 0
    for i, (score, hits, c) in enumerate(results, 1):
        ir = "examples/%s.yaml" % c["slug"]
        print("\n  [%d] %s（%s） · 匹配度 %d · 质量起点 %s · 改造难度 %s" %
              (i, c["slug"], c["genre"], score, c["quality"], c["difficulty"]))
        print("      命中: %s" % ", ".join(hits))
        print("      现成机制: %s" % " / ".join(c["mechanics"]))
        if c["gaps"]:
            print("      需补齐: %s（跑 quality_doctor.py 看具体改法）" % ", ".join(c["gaps"]))
        print("      %s" % c["note"])
        print("      起手: python scripts/new_project.py --genre <对应题材> --name <作品名>")
        print("            或直接 cp %s examples/<新作品>.yaml 再改" % ir)
    print("\n  下一步：写 IR → 构建 → python scripts/quality_doctor.py <产物> 看缺口")
    print("MATCH_SCAFFOLD_OK")
    if a.json:
        out = [{"slug": c["slug"], "score": s, "hits": h, "quality": c["quality"],
                "difficulty": c["difficulty"], "mechanics": c["mechanics"],
                "gaps": c["gaps"]} for s, h, c in results]
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
