#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""视觉素材真实审计：识别「占位素材」与「有设计感的素材」。

为什么需要：quality_gate.analyze_appearance 只查「SVG 里有没有 linearGradient 字符串」，
于是 12×12 的白圆点（platformer 的真实素材）和精心绘制的角色在它眼里都是「素材」。
本工具从**内容复杂度**入手，识别：
  - 占位素材：极小尺寸 / 元素过少 / 单色 / 纯圆点矩形
  - 真实素材：足够尺寸 / 多元素 / 多颜色 / 渐变+阴影+描边的组合

输出每张被引用素材的 grade（placeholder/basic/decent/rich）与全局视觉分，
让「画面丑」变成可量化、可追踪的指标。

用法：
    python scripts/audit_assets.py x.sb3
    python scripts/audit_assets.py x.sb3 --json out.json
    python scripts/audit_assets.py x.sb3 --fail-on-placeholder   # 有占位素材就退出1
"""
import argparse
import io
import json
import os
import re
import sys
import zipfile

# 占位素材特征
TINY_WHITESPACE = re.compile(r"^\s*$")
SVG_TAG = re.compile(r"<([a-zA-Z]+)\b")


def _svg_complexity(text):
    """返回 SVG 的复杂度指标。"""
    tags = SVG_TAG.findall(text)
    shape_tags = [t for t in tags if t.lower() in (
        "path", "circle", "ellipse", "rect", "polygon", "polyline", "line")]
    colors = set(c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", text))
    has_grad = "linearGradient" in text or "radialGradient" in text
    has_shadow = bool(re.search(r"<filter\b|filter\s*=", text, re.I))
    has_stroke = bool(re.search(r"\bstroke\s*=", text, re.I))
    # 解析尺寸
    m = re.search(r'\bwidth\s*=\s*["\']?(\d+(?:\.\d+)?)', text)
    w = float(m.group(1)) if m else 0
    m = re.search(r'\bheight\s*=\s*["\']?(\d+(?:\.\d+)?)', text)
    h = float(m.group(1)) if m else 0
    return {
        "bytes": len(text.encode("utf-8")),
        "shapes": len(shape_tags),
        "colors": len(colors),
        "gradient": has_grad,
        "shadow": has_shadow,
        "stroke": has_stroke,
        "width": w, "height": h,
        "viewbox": bool(re.search(r"viewBox\s*=", text, re.I)),
    }


def _grade_svg(m):
    """分级：placeholder / basic / decent / rich。"""
    # 白圆点、极小尺寸、极少元素 → 占位
    if m["width"] <= 24 and m["height"] <= 24 and m["shapes"] <= 2:
        return "placeholder", "尺寸≤24且元素≤2（典型占位圆点）"
    if m["bytes"] < 300 or m["shapes"] <= 1:
        return "placeholder", "内容<300B或形状≤1"
    if m["colors"] <= 1 and not m["gradient"]:
        return "basic", "单色无渐变"
    score = 0
    score += min(m["shapes"], 8)          # 元素丰富度 0-8
    score += min(m["colors"], 5)          # 颜色多样性 0-5
    score += 3 if m["gradient"] else 0
    score += 2 if m["shadow"] else 0
    score += 1 if m["stroke"] else 0
    if score >= 15:
        return "rich", "多元素+多色+渐变+阴影"
    if score >= 8:
        return "decent", "有基本设计层次"
    return "basic", "简单图形，缺少设计层次"


def _png_complexity(data):
    """PNG 复杂度：尺寸 + 文件熵（压缩后体积/像素数近似）。"""
    w = h = 0
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w = int.from_bytes(data[16:20], "big")
        h = int.from_bytes(data[20:24], "big")
    # 颜色数：像素画/线稿/文字图（Cyberpunk Ninja 的 2520 张素材都是这种）压缩率极高，
    # 字节数小 ≠ 占位。有 PIL 就用颜色数判，没有才退回字节数。
    colors = -1
    try:
        import io as _io
        from PIL import Image
        im = Image.open(_io.BytesIO(data)).convert("RGBA")
        cs = im.getcolors(maxcolors=4096)
        colors = len(cs) if cs is not None else 4096
    except Exception:
        pass
    return {"bytes": len(data), "width": w, "height": h, "colors": colors}


def _grade_png(m):
    w, h = m["width"], m["height"]
    c = m.get("colors", -1)
    if w <= 24 and h <= 24:
        return "placeholder", "尺寸≤24（典型占位图）"
    if c == 1:
        return "placeholder", "纯色块（只有 1 种颜色）"
    if c == 2:
        return "basic", "两色图（线稿 / 文字）"
    if c >= 16 and w * h >= 64 * 64:
        return "rich", "多色且尺寸充足"
    if c >= 3:
        return "decent", "有多色细节"
    # 没装 PIL 时退回字节数启发（旧口径）
    if m["bytes"] < 1000:
        return "placeholder", "文件<1KB（几乎肯定是纯色块）"
    if m["bytes"] < 5000:
        return "basic", "内容简单"
    return "decent", "有一定细节"



def _is_glyph(cname, owner):
    """系统生成的数字字形/标签（digit_display 展开），设计上就该简单，不算占位。"""
    c = str(cname).strip()
    if c.isdigit() and len(c) <= 2:
        return True
    if "标签" in c or c.startswith("label") or c.endswith("_标签"):
        return True
    return False


def audit(sb3):
    with zipfile.ZipFile(sb3) as z:
        names = z.namelist()
        try:
            d = json.loads(z.read("project.json"))
        except Exception:
            d = {"targets": []}
        # 只审计被引用的素材
        ref = {}
        for t in d.get("targets", []):
            owner = t.get("name", "?")
            for c in t.get("costumes", []) + t.get("sounds", []):
                md5 = str(c.get("assetId") or c.get("md5ext") or "").split(".")[0].lower()
                if md5:
                    ref[md5] = (owner, c.get("name", "?"))
        items = []
        for n in names:
            stem = n[:-4].lower().split("/")[-1] if "." in n else n.lower()
            # md5ext 可能是 name.png 形式，stem 取不到就跳过
            key = stem.split(".")[0]
            if key not in ref:
                continue
            owner, cname = ref[key]
            if n.lower().endswith(".svg"):
                txt = z.read(n).decode("utf-8", "ignore")
                m = _svg_complexity(txt)
                grade, why = _grade_svg(m)
            elif n.lower().endswith(".png"):
                m = _png_complexity(z.read(n))
                grade, why = _grade_png(m)
            else:
                continue
            if _is_glyph(cname, owner):
                grade, why = "glyph", "数字字形/标签（digit_display 系统生成，非设计素材）"
            items.append({
                "file": n, "owner": owner, "costume": cname,
                "grade": grade, "why": why, **m,
            })
    # 全局视觉分：被引用「设计素材」中 decent+ 占比 × 10（字形/标签不计入分母）
    design = [x for x in items if x["grade"] != "glyph"]
    good = sum(1 for x in design if x["grade"] in ("decent", "rich"))
    placeholders = [x for x in design if x["grade"] == "placeholder"]
    visual_score = round(good / len(design) * 10, 1) if design else 0
    return {
        "sb3": sb3, "items": items, "visual_score": visual_score,
        "total_assets": len(items), "good_assets": good,
        "placeholders": placeholders,
    }


def main():
    ap = argparse.ArgumentParser(description="视觉素材真实审计（识别占位素材）")
    ap.add_argument("sb3")
    ap.add_argument("--json", help="输出 JSON")
    ap.add_argument("--fail-on-placeholder", action="store_true",
                    help="存在占位素材时退出码 1（用于门禁）")
    a = ap.parse_args()
    if not os.path.exists(a.sb3):
        sys.stderr.write("[错误] 文件不存在: %s\n" % a.sb3)
        return 2
    r = audit(a.sb3)
    print("=" * 64)
    print("视觉素材审计 · %s" % os.path.basename(r["sb3"]))
    print("=" * 64)
    print("  被引用素材 %d 个 | 有设计感 %d 个 | 占位 %d 个 | 视觉分 %.1f/10" %
          (r["total_assets"], r["good_assets"], len(r["placeholders"]), r["visual_score"]))
    bad = [x for x in r["items"] if x["grade"] in ("placeholder", "basic")]
    if bad:
        print("\n  需要改进的素材:")
        for x in sorted(bad, key=lambda z: (z["grade"] == "basic", z["file"]))[:15]:
            print("    [%s] %-24s %-12s %s" %
                  (x["grade"], x["file"][:24], "%dx%d" % (x["width"], x["height"]), x["why"]))
    if r["placeholders"]:
        print("\n  ⚠ %d 个占位素材会直接毁掉画面观感，必须替换。" % len(r["placeholders"]))
    print("ASSET_AUDIT_OK  visual=%.1f placeholders=%d" %
          (r["visual_score"], len(r["placeholders"])))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=2)
    if a.fail_on_placeholder and r["placeholders"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
