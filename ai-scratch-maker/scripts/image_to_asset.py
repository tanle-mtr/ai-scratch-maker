"""多来源图片 -> 本地合规素材文件（ai-scratch-maker 自有实现）。

解决的问题：AI 生成 IR 时常常手里只有 SVG 字符串 / base64 / data URL / 网络图片地址，
而 build_sb3.py 的 asset: 只认本地文件。本工具把这些来源统一落成 examples/assets/ 下
的标准 png/svg 文件，再让 IR 用普通 asset: 路径引用（缓存、校验、门禁全都自然生效）。

支持的 --source：
  1. 本地文件路径          --source hero.png
  2. SVG 字符串            --source '<svg .../>'
  3. 裸 base64             --source iVBORw0...  --fmt png
  4. data URL              --source data:image/png;base64,...
  5. http(s) URL           --source https://example.com/hero.svg

铁律17 合规：SVG 里的 <text>/<filter>/<mask>/<clipPath>/<pattern>/<image> 会被拒绝
（Scratch 3 不支持这些元素，会渲染成空白或方块）。用 --allow-raw 可跳过检查（不推荐）。

用法：
    python scripts/image_to_asset.py --name 英雄 --source '<svg .../>' --out assets/hero.svg
    python scripts/image_to_asset.py --name 头像 --source data:image/png;base64,XXX --out assets/avatar.png
    python scripts/image_to_asset.py --name 封面 --source https://... --out assets/cover.png
"""
import argparse
import base64
import io
import os
import re
import sys
import urllib.request

FORBIDDEN_SVG = re.compile(
    r"<(text|filter|mask|clipPath|pattern|image)\b", re.I)
MAGIC = [(b"\x89PNG\r\n\x1a\n", "png"), (b"<svg", "svg")]


def sniff(data):
    head = data[:32].lstrip()
    for magic, fmt in MAGIC:
        if head.startswith(magic) or data.startswith(magic):
            return fmt
    if head.startswith(b"<?xml") and b"<svg" in data[:512]:
        return "svg"
    return None


def resolve(source, fmt=None, timeout=15):
    """返回 (bytes, 'png'|'svg')。"""
    s = source.strip()
    if s.startswith("data:image/"):
        head, _, rest = s.partition(",")
        if ";base64" not in head.lower():
            raise ValueError("data URL 只支持 base64 编码（含 ;base64）")
        data = base64.b64decode(rest)
        return data, sniff(data) or fmt or "png"
    # URL
    if s.startswith(("http://", "https://")):
        req = urllib.request.Request(s, headers={"User-Agent": "ai-scratch-maker/0.24"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
        return data, sniff(data) or fmt or "png"
    # SVG 字符串
    if s.startswith("<svg") or s.startswith("<?xml"):
        return s.encode("utf-8"), "svg"
    # 本地文件
    if os.path.isfile(s):
        with open(s, "rb") as f:
            data = f.read()
        return data, sniff(data) or fmt or os.path.splitext(s)[1].lstrip(".").lower()
    # 裸 base64
    try:
        data = base64.b64decode(s, validate=True)
    except Exception as exc:
        raise ValueError("无法识别 --source：不是文件/URL/SVG/base64（%s）" % exc)
    detected = sniff(data) or fmt
    if not detected:
        raise ValueError("无法判断 base64 图片格式，请显式传 --fmt png 或 --fmt svg")
    return data, detected


def main():
    ap = argparse.ArgumentParser(description="多来源图片 -> 本地合规素材")
    ap.add_argument("--name", required=True, help="素材名（建议英文/拼音，便于 IR 引用）")
    ap.add_argument("--source", required=True, help="图片来源，见文件头说明")
    ap.add_argument("--out", required=True, help="输出路径（.png 或 .svg）")
    ap.add_argument("--fmt", choices=("png", "svg"), help="来源格式无法判断时显式指定")
    ap.add_argument("--allow-raw", action="store_true",
                    help="跳过铁律17 SVG 元素检查（不推荐）")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    try:
        data, fmt = resolve(a.source, a.fmt)
    except Exception as e:
        sys.stderr.write("[错误] %s\n" % e)
        return 2
    if fmt not in ("png", "svg"):
        sys.stderr.write("[错误] Scratch 只支持 png/svg，检测到 %r\n" % fmt)
        return 2
    # 输出后缀与格式必须一致，否则 build_sb3 按后缀处理会出错
    want = os.path.splitext(a.out)[1].lstrip(".").lower()
    if want and want != fmt:
        sys.stderr.write("[错误] 输出后缀 .%s 与图片格式 %s 不一致\n" % (want, fmt))
        return 2
    out = a.out if a.out.lower().endswith("." + fmt) else a.out + "." + fmt
    if fmt == "svg":
        text = data.decode("utf-8", errors="replace")
        if not a.allow_raw:
            bad = FORBIDDEN_SVG.findall(text)
            if bad:
                sys.stderr.write(
                    "[错误] SVG 含 Scratch 不支持的元素 %s（铁律17）。"
                    "请用矢量路径代替，或 --allow-raw 强制写出（不推荐）\n" %
                    ", ".join(sorted(set(bad))))
                return 3
    d = os.path.dirname(os.path.abspath(out))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(out, "wb") as f:
        f.write(data)
    if not a.quiet:
        rel = os.path.relpath(out).replace("\\", "/")
        print("[生成] %s（%d B，%s）" % (out, len(data), fmt))
        print("IR 里这样引用：asset: %s" % rel)
    return 0


if __name__ == "__main__":
    sys.exit(main())
