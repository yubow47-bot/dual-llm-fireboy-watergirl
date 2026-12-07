"""安全网：改结构（不改行为）前后各跑一遍，比一比是不是一字不差。

不调模型：用一局真跑记下来的回话（responses.jsonl）当模型——同一个人、同一种调用、同一拍问的，就给当时的回话；
局面走岔了、当时没问过的，给这个人这种调用最近一次的回话。所以行为是确定的，前后两版代码拿到的回话一样。
比的是：每次喂给模型的全文、每拍记录、宏动作、念头、说的话、重放、死后停顿、思考板、summary。

用法：
  python tools/golden.py <输出目录>            跑全部场景，把整理好的结果写进输出目录
  python tools/golden.py --diff <目录A> <目录B>  比两次的结果
场景：replay（录好的回话，400 拍）、resume（接着 replay 再跑 100 拍）、mock（通关键表）、death（一直往右送死，150 拍）。
"""
import bisect
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import foresee  # noqa: E402
import models  # noqa: E402
import play  # noqa: E402

SRC = os.path.join(HERE, "实战记录", "复盘参考", "第19局_20261119_225949")
FILES = ["prompts.jsonl", "responses.jsonl", "talk.jsonl", "beats.jsonl", "macros.jsonl", "thoughts.jsonl",
         "replay.jsonl", "pauses.jsonl", "board_fire.md", "board_water.md", "summary.json"]


class Recorded:
    """录好的回话：按（谁, 哪种调用, 哪一拍）取。"""

    def __init__(self, src):
        self.at, self.ts = {}, {}
        for ln in open(os.path.join(src, "responses.jsonl"), encoding="utf-8"):
            c = json.loads(ln)
            k = (c["who"], c["mode"])
            self.at.setdefault(k + (c["t"],), []).append((c.get("content") or "", c.get("usage")))
        for who, mode, t in self.at:
            self.ts.setdefault((who, mode), []).append(t)
        for v in self.ts.values():
            v.sort()

    def get(self, who, mode, t):
        q = self.at.get((who, mode, t))
        if q:
            return q.pop(0) if len(q) > 1 else q[0]
        ts = self.ts.get((who, mode)) or self.ts.get((who, "brain"))
        i = bisect.bisect_right(ts, t) - 1
        return self.at[(who, mode if (who, mode) in self.ts else "brain", ts[max(i, 0)])][0]


def install(rec):
    """把“调模型”换成照录好的回话答（只换网络那一层，解析、重试、记账都照真的走）。"""
    def call(self, who, messages, mode, t=0):
        content, usage = rec.get(who, mode, t)
        with self.lock:
            self.calls.append({"t": t, "who": who, "mode": mode, "model": play.MODEL[who], "sec": 0,
                               "usage": usage, "content": content, "reasoning": None})
        return content
    models.Models.call = call


def quiet(run):
    run.emit = lambda text="": None
    return run


def tidy(raw, out):
    """整理成可比的样子：线程里写的（提示、回话）按内容排好；去掉目录名和耗时。"""
    os.makedirs(out, exist_ok=True)
    for name in FILES:
        p = os.path.join(raw, name)
        if not os.path.exists(p):
            continue
        text = open(p, encoding="utf-8").read()
        if name in ("prompts.jsonl", "responses.jsonl"):
            rows = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
            for r in rows:
                r.pop("sec", None)
            rows.sort(key=lambda r: json.dumps(r, ensure_ascii=False, sort_keys=True))
            text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
        elif name == "summary.json":
            s = json.loads(text)
            s.pop("dir", None)
            text = json.dumps(s, ensure_ascii=False, indent=1, sort_keys=True)
        open(os.path.join(out, name), "w", encoding="utf-8").write(text)


def run_all(out):
    tmp = tempfile.mkdtemp(prefix="golden_")
    rec = Recorded(SRC)
    real_call = models.Models.call
    try:
        install(rec)
        foresee.SKILL_ALL = 3000
        r = quiet(play.Run("adventure:1", tmp, None))
        r.play(400)
        tidy(r.dir, os.path.join(out, "replay"))
        print("replay", r.deaths, "死", len(r.rec.beats), "拍", flush=True)

        r2 = quiet(play.Run("adventure:1", tmp, None))
        r2.resume(r.dir)
        r2.play(100)
        tidy(r2.dir, os.path.join(out, "resume"))
        print("resume", len(r2.rec.beats), "拍", flush=True)

        models.Models.call = real_call
        foresee.SKILL_ALL, foresee.WHOLE_ALL = 200, 500   # 和 play.py --mock 一样
        r3 = quiet(play.Run("adventure:1", tmp, play.mock_brain(), play.solution_keys("adventure:1")))
        s3 = r3.play(400)
        tidy(r3.dir, os.path.join(out, "mock"))
        print("mock won", s3["won"], "leaks", s3["leaks"], flush=True)

        r4 = quiet(play.Run("adventure:1", tmp, play.mock_brain({"fire": ["往右一直走"], "water": ["站着不动"]})))
        r4.play(150)
        tidy(r4.dir, os.path.join(out, "death"))
        print("death", r4.deaths, "死", flush=True)
    finally:
        models.Models.call = real_call
        shutil.rmtree(tmp, ignore_errors=True)


def diff(a, b):
    bad = 0
    for scen in sorted(os.listdir(a)):
        for name in FILES:
            pa, pb = os.path.join(a, scen, name), os.path.join(b, scen, name)
            ta = open(pa, encoding="utf-8").read() if os.path.exists(pa) else None
            tb = open(pb, encoding="utf-8").read() if os.path.exists(pb) else None
            if ta == tb:
                continue
            bad += 1
            la, lb = (ta or "").splitlines(), (tb or "").splitlines()
            i = next((i for i, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
            print(f"不一样：{scen}/{name}（{len(la)} 行 vs {len(lb)} 行，第 {i + 1} 行起）")
            print("  A:", (la[i] if i < len(la) else "（没有）")[:400])
            print("  B:", (lb[i] if i < len(lb) else "（没有）")[:400])
    print("全部一样" if not bad else f"{bad} 个文件不一样")
    return bad


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1] == "--diff":
        sys.exit(1 if diff(sys.argv[2], sys.argv[3]) else 0)
    run_all(sys.argv[1])
