"""合作机关实测：要两人配合机关的真实局面，两个候选模型各想一遍，比打算和点名的下几步（不看台词）。

题目：第 22 局后半段（第 1 关按钮层：按钮、拉杆、两块会动的平台）
  里 Haiku 当脑子时的真实提示（带原截图），原样发。只挑提示里看得到按钮或滑轮的局面。
用法：python 工具/coop_test.py [每局题数=8] [档位=medium] [模型 A] [模型 B]
输出 工具/readtest/coop_<档位>.json：每题两边的目标、打算、点名的下几步、说的话、秒数、花费。判断靠人读。
"""
import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "工具"))
import nanny_test as nt  # noqa: E402  （同一套取题、发请求）

N = int(sys.argv[1]) if len(sys.argv) > 1 else 8
EFFORT = sys.argv[2] if len(sys.argv) > 2 else "medium"
MODELS = sys.argv[3:5] if len(sys.argv) > 4 else ["z-ai/glm-5.3-flash", "deepseek/deepseek-v4.1-flash-1017"]
OUT = os.path.join(HERE, "工具", "readtest", f"coop_{EFFORT}.json")
PICK = {22: ("实战记录/复盘参考/第22局_100-400拍_20261120_011007", 150, "按钮")}


def items():
    out = []
    rnd = random.Random(11)
    for g, (run, t_min, word) in PICK.items():
        d = os.path.join(HERE, run)
        ps = [json.loads(l) for l in open(os.path.join(d, "prompts.jsonl"), encoding="utf-8")]
        cand = [p for p in ps if p["mode"] == "brain" and p["t"] >= t_min and word in p["user"]]
        for p in rnd.sample(cand, min(N, len(cand))):
            out.append({"game": g, "t": p["t"], "who": p["who"], "system": p["system"], "user": p["user"],
                        "image": os.path.join(d, p["image"]) if p.get("image") else None, "orig_plan": ""})
    return out


def main():
    nt.EFFORT = EFFORT
    its = items()
    jobs = [(m, it) for it in its for m in MODELS]
    with ThreadPoolExecutor(16) as ex:
        res = list(ex.map(lambda j: (j, nt.ask(j[0], j[1])), jobs))
    out = [{"model": m, "game": it["game"], "t": it["t"], "who": it["who"], **r} for (m, it), r in res]
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for m in MODELS:
        ok = [x for x in out if x["model"] == m and x.get("ok")]
        secs = sorted(x["sec"] for x in ok)
        print(f"{m:36s} 有效 {len(ok)}/{len(its)}  中位秒 {secs[len(secs) // 2] if secs else '-'}  "
              f"花费 ${sum(x['cost'] for x in ok):.3f}")
    print("全部回答在", OUT)


if __name__ == "__main__":
    main()
