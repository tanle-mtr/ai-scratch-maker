#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""广播接线检查：找出「有人收、没人发」或「有人发、没人收」的广播（死链）。

为什么要有：star_whack 曾出过「开始游戏」vs「游戏开始」两个名字只差字序 →
点开始按钮后 游戏状态=1，但星灵克隆/倒计时监听的是另一个名字，永远不触发；
所有分数/造型/规则检查都是绿的，只有真玩才发现「星星不出来」。
本脚本在产物的 project.json 层面做静态对账，秒级暴露这类断链。

用法:
    python scripts/check_broadcast_wiring.py [sb3 ...]     # 不给参数则扫 examples/output/*.sb3
"""
import collections
import glob
import json
import os
import sys
import zipfile

SEND_OPS = ("event_broadcast", "event_broadcastandwait")
RECV_OP = "event_whenbroadcastreceived"


def audit(sb3):
    d = json.loads(zipfile.ZipFile(sb3).read("project.json"))
    sent = collections.Counter()
    recv = collections.Counter()
    for t in d.get("targets", []):
        for b in (t.get("blocks") or {}).values():
            if not isinstance(b, dict):
                continue
            op = b.get("opcode")
            if op in SEND_OPS:
                inp = (b.get("inputs") or {}).get("BROADCAST_INPUT") or []
                v = inp[1] if len(inp) > 1 else None
                if isinstance(v, list) and len(v) > 1:
                    nm = v[1]
                else:
                    nm = str(v)
                sent[str(nm)] += 1
            elif op == RECV_OP:
                nm = ((b.get("fields") or {}).get("BROADCAST_OPTION") or [None])[0]
                recv[str(nm)] += 1
    return {
        "recv_only": sorted(k for k in recv if k not in sent),
        "send_only": sorted(k for k in sent if k not in recv),
        "names": len(set(sent) | set(recv)),
    }


def main(argv):
    files = argv[1:] or sorted(glob.glob(os.path.join("examples", "output", "*.sb3")))
    if not files:
        sys.stderr.write("找不到 sb3\n")
        return 2
    bad = 0
    for f in files:
        r = audit(f)
        if r["recv_only"] or r["send_only"]:
            bad += 1
            print("  %-44s 收无发=%s 发无收=%s" % (
                os.path.basename(f), r["recv_only"][:6], r["send_only"][:6]))
    print("scanned %d, mismatched %d" % (len(files), bad))
    print("BROADCAST_WIRING_OK" if bad == 0 else "BROADCAST_WIRING_ISSUES %d" % bad)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
