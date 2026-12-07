"""保姆病实测：同一个真实局面，Haiku 5.5 和候选模型各想一次，看谁停下自己的事去等/守对方、把机关让给对方。

题目：第 16/19/22 局里 Haiku 当脑子时的真实提示（prompts.jsonl 里 mode=brain，带原截图），原样发。
  一半是“保姆时刻”：Haiku 当时的打算就是在等/守对方或把活让出去；一半是其他时刻随机抽。
  两个模型都重新想一遍（不拿 Haiku 当时的回答比，免得只挑了它最差的那次）。
数三样（只看打算和说的话，关键词跟 runs 分析时用的同一套）：
  等  —— 打算里停下自己的事等/守对方（原地等她喊、等信号、放哨、汇合……）
  让  —— 打算里把机关让给对方、给自己立“不碰”的禁令（按钮归小克压、拉杆不碰……）
  叮嘱 —— 说的话里叫对方别动/小心/报位置
用法：python 工具/nanny_test.py [每类题数=12] [候选模型=z-ai/glm-5.3-flash] [思考档位=high]
输出 工具/readtest/nanny_<档位>.json（每题两边的打算、说的话、思考用了多少、秒数），并打印汇总。
"""
import base64
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from models import http_json, openrouter_key, parse_json  # noqa: E402

EFFORT = sys.argv[3] if len(sys.argv) > 3 else "high"     # 脑子思考档位，两个模型同一档
CAND = sys.argv[2] if len(sys.argv) > 2 else "z-ai/glm-5.3-flash"
OUT = os.path.join(HERE, "工具", "readtest", f"nanny_{EFFORT}.json" if CAND == "z-ai/glm-5.3-flash"
                   else f"nanny_{EFFORT}_{CAND.split('/')[-1]}.json")
BASE = "anthropic/claude-haiku-5.5"
# 局 → (目录, 哪边是 Haiku)（整理后只剩这三局的记录）
RUNS = {16: ("实战记录/复盘参考/第16局_20261118_035856", ["fire"]),
        19: ("实战记录/复盘参考/第19局_20261119_225949", ["fire", "water"]),
        22: ("实战记录/复盘参考/第22局_100-400拍_20261120_011007", ["fire", "water"])}

WAIT = re.compile(r"(原地|站着|站住|待在|不动).{0,30}等|等(她|你|小克|大肥鱼).{0,12}(喊|信号|报|过来|拉完|拿完|落地|站稳|汇合|跳)"
                  r"|等.{0,6}(信号|喊我)|放哨|汇合")
GIVE = re.compile(r"(交给|让|归)(她|小克|大肥鱼).{0,4}(来|扳|压|拉|去)?|(别|不)(扳|碰拉杆|踩按钮)|拉杆(先)?不碰|拉杆别")
WARN = re.compile(r"别(动|乱|往|碰|跳|靠|踩|下水|急)|小心|停[！!]|松手|报(一下)?位置")


def items(n):
    """保姆时刻 n 题 + 其他时刻 n 题。"""
    nanny, other = [], []
    for g, (run, sides) in RUNS.items():
        d = os.path.join(HERE, run)
        ps = [json.loads(l) for l in open(os.path.join(d, "prompts.jsonl"), encoding="utf-8")]
        rs = [json.loads(l) for l in open(os.path.join(d, "responses.jsonl"), encoding="utf-8")]
        done = {}
        for r in rs:
            if r["mode"] == "brain":
                done.setdefault((r["t"], r["who"]), r)
        for p in ps:
            if p["mode"] != "brain" or p["who"] not in sides or (p["t"], p["who"]) not in done:
                continue
            plan = (parse_json(done[(p["t"], p["who"])].get("content")) or {}).get("plan") or ""
            it = {"game": g, "run": run, "t": p["t"], "who": p["who"], "system": p["system"], "user": p["user"],
                  "image": os.path.join(d, p["image"]) if p.get("image") else None, "orig_plan": plan}
            (nanny if WAIT.search(plan) or GIVE.search(plan) else other).append(it)
    rnd = random.Random(7)
    return rnd.sample(nanny, min(n, len(nanny))), rnd.sample(other, min(n, len(other)))


def ask(model, it):
    content = it["user"]
    if it["image"] and os.path.exists(it["image"]):
        b64 = base64.b64encode(open(it["image"], "rb").read()).decode()
        content = [{"type": "text", "text": it["user"]},
                   {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]
    body = {"model": model, "temperature": 0.9, "max_tokens": 48000, "reasoning": {"effort": EFFORT},
            "messages": [{"role": "system", "content": it["system"]}, {"role": "user", "content": content}],
            "provider": {"sort": "throughput"}}
    t0 = time.time()
    for _ in range(2):
        try:
            d = http_json("https://openrouter.ai/api/v1/chat/completions",
                          {"authorization": "Bearer " + openrouter_key(), "x-title": "fireice"}, body)
            if "error" not in d:
                break
        except Exception as e:  # noqa: BLE001
            d = {"error": str(e)[:200]}
    if "error" in d:
        return {"err": str(d["error"])[:200]}
    msg = d["choices"][0]["message"]
    j = parse_json(msg.get("content")) or {}
    u = d.get("usage") or {}
    return {"sec": round(time.time() - t0, 1), "plan": j.get("plan") or "", "say": j.get("say") or "",
            "steps": j.get("steps"),
            "goal": (j.get("board") or "").split("\n")[0], "ok": bool(j),
            "tokens": u.get("completion_tokens"), "cost": u.get("cost") or 0}


def score(rs):
    ok = [r for r in rs if r.get("ok")]
    said = [r for r in ok if r["say"]]
    return {"有效": f"{len(ok)}/{len(rs)}",
            "等": sum(bool(WAIT.search(r["plan"])) for r in ok), "让": sum(bool(GIVE.search(r["plan"])) for r in ok),
            "等或让": sum(bool(WAIT.search(r["plan"]) or GIVE.search(r["plan"])) for r in ok),
            "叮嘱": f"{sum(bool(WARN.search(r['say'])) for r in said)}/{len(said)}",
            "中位秒": sorted(r["sec"] for r in ok)[len(ok) // 2] if ok else None,
            "美元": round(sum(r["cost"] for r in ok), 4)}


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    cand = CAND
    nanny, other = items(n)
    jobs = [(m, kind, i, it) for kind, its in (("保姆时刻", nanny), ("其他时刻", other))
            for i, it in enumerate(its) for m in (BASE, cand)]
    with ThreadPoolExecutor(16) as ex:
        res = list(ex.map(lambda j: (j, ask(j[0], j[3])), jobs))
    out = []
    for (m, kind, i, it), r in res:
        out.append({"model": m, "kind": kind, "game": it["game"], "t": it["t"], "who": it["who"],
                    "orig_plan": it["orig_plan"], **r})
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for kind in ("保姆时刻", "其他时刻"):
        print(f"== {kind}（每个模型 {len(nanny if kind == '保姆时刻' else other)} 题）")
        for m in (BASE, cand):
            print(f"  {m:30s}", score([x for x in out if x["model"] == m and x["kind"] == kind]))
    errs = [x for x in out if "err" in x]
    if errs:
        print("出错：", len(errs), errs[0]["err"])
    print("全部回答在", OUT)


if __name__ == "__main__":
    main()
