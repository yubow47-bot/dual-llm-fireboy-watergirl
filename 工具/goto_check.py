"""检查身体的“去哪儿”在真局面里走不走得到：假脑子每个念头都点一个还没去过的“去……”，跑一段，看每个动作怎么结束。
不调模型。用法：python tools/goto_check.py [拍数] [关卡]
“到了”= 走到了；中途走岔了身体会自己重找（macros.jsonl 里的 refit），去不了就原地等。
"""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import play  # noqa: E402


def mock(who, run, mode, round_i):
    """在后台线程里答：只读这个念头开始时拍下的菜单（menu_seen），不碰局面。"""
    me = run.people[who]
    done = {m["name"] for m in list(run.rec.macros) if m["who"] == who and str(m.get("end", "")).startswith("到了")}
    names = [v[1] for _i, v in sorted(me.menu_seen.items())]
    cur = me.cur.name
    if cur.startswith(("去", "站到", "把拉杆")) and me.cur.done is None:
        return {"plan": "（自测）接着去", "steps": [cur] if cur in names else []}
    for pref in ("去拿", "去 行", "站到", "把拉杆", "去"):
        for n in names:
            if n.startswith(pref) and n not in done:
                return {"plan": "（自测）到处走走", "steps": [n]}
    return {"plan": "（自测）没地方去了", "steps": ["站着不动"]}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    beats = int(sys.argv[1]) if len(sys.argv) > 1 else 150
    level = sys.argv[2] if len(sys.argv) > 2 else "adventure:1"
    run = play.Run(level, os.path.join(play.HERE, "实战记录"), mock)
    run.emit = lambda text="": None
    s = run.play(beats)
    ends = Counter()
    for m in run.rec.macros:
        if m["name"].startswith(("去", "站到", "把拉杆")):
            e = str(m.get("end", ""))
            ends[e.split("（")[0]] += 1
            print(f"{m['who']:5} t{m['t0']:>4}-{m.get('t1', ''):>4} {m['name']} → {e}"
                  + (f"  重找 {m['refit']} 次" if m.get("refit") else ""))
    print(dict(ends))
    print("死", s["deaths"], "最高", s["best_row"], "站着不动的拍数", s["idle_beats"], "目录", s["dir"])
