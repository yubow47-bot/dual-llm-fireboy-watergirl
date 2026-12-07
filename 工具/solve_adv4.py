"""冒险第 4 关：用执行器的找路（foresee.plan_many）一段段找出通关按键，验证内核里这关真能过。

每一段：谁、到什么样子算到（条件）、找路的范围。另一个人站着不动。找到就照着按，再接下一段。
录下的逐拍按键写到 关卡/solution_adventure_4.json（之后原样重放就能通关，内核是确定性的）。
用法：python tools/solve_adv4.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import foresee  # noqa: E402
import kernel  # noqa: E402


class Goal:
    def __init__(self, f):
        self.f = f

    def done(self, g, who):
        p = g.p[who]
        return p["alive"] and abs(p["vx"]) < 1.0 and self.f(g, p)   # 站稳了才算到（带着速度停不住，会滑进池子）


def on(p, x0, x1, y0, y1):
    return p["ground"] and x0 <= p["x"] <= x1 and y0 <= p["y"] <= y1


LEGS = [
    ("fire", "左井 行22 的台子", lambda g, p: on(p, 11.5, 15.5, 19.5, 21.2)),
    ("fire", "拉杆1 推向左（平台1 去右井）", lambda g, p: g.levers[0]["lean"] == -1 and p["ground"]),
    ("water", "右井 行22 的台子", lambda g, p: on(p, 23, 27, 19.5, 21.2)),
    ("water", "拉杆2 推向右（平台2 去左井）", lambda g, p: g.levers[1]["lean"] == 1 and p["ground"]),
    ("fire", "左井 行16 的台子", lambda g, p: on(p, 11.5, 15.5, 13.5, 15.2)),
    ("fire", "拉杆3 推向左（平台3 去右井）", lambda g, p: g.levers[2]["lean"] == -1 and p["ground"]),
    ("water", "右井 行10 的台子", lambda g, p: on(p, 23, 27, 7.5, 9.2)),
    ("fire", "顶上通道（行 1–3）", lambda g, p: p["y"] < 3.5 and p["ground"]),
    ("water", "顶上通道（行 1–3）", lambda g, p: p["y"] < 3.5 and p["ground"] and p["x"] < 24.3),
    ("fire", "火门", lambda g, p: g.doors["fire"]["at"]),
    ("water", "水门", lambda g, p: g.doors["water"]["at"]),
]


def main(legs=LEGS, budget=200, nodes=150000):
    g = foresee.fork("adventure:4", [])   # 和真跑一样：先空跑一拍站稳，再从 0 计时
    g.dry = True                         # 找路会读档：钻石只记下、不真销毁（不然读档后指着已销毁的夹具）
    script = []
    for who, name, f in legs:
        other = foresee.OTHER[who]
        found = foresee.plan_many(g, who, [Goal(f)], budget=budget, max_nodes=nodes)
        if 0 not in found:
            print(f"✗ {who} 找不到：{name}（{g.p[who]['x']:.1f},{g.p[who]['y']:.1f}）")
            break
        for keys, _x, _y in found[0]:
            ev = g.beat({who: set(keys), other: set()})
            script.append({who: sorted(keys), other: []})
            for e in ev:
                if e["type"] in ("death", "lever", "gem", "win"):
                    print("   ", e)
        p = g.p[who]
        print(f"✓ t={g.t:3d} {who} {name}：({p['x']:.1f},{p['y']:.1f})")
        if g.over:
            break
    for _ in range(40):                  # 两人都站在门口，等门开完
        if g.over:
            break
        g.beat({})
        script.append({"fire": [], "water": []})
    print(kernel.render(g))
    return g, script


def replay(script):
    """在全新的局面上原样重放（真销毁钻石，不读档），看是不是同样通关。"""
    g = foresee.fork("adventure:4", [])
    ev = []
    for keys in script:
        ev += g.beat({w: set(keys[w]) for w in kernel.WHO})
        if g.over:
            break
    return g, ev


if __name__ == "__main__":
    g, script = main()
    if g.over == "win":
        g2, ev = replay(script)
        print("重放：", g2.over, g2.result() if g2.over == "win" else "",
              "pulley 位置", [tuple(round(v, 2) for v in s["body"].position) for s in g2.pulleys[0]["sides"]])
        if g2.over == "win":
            out = os.path.join(HERE, "关卡", "solution_adventure_4.json")
            json.dump({w: [k[w] for k in script] for w in kernel.WHO}, open(out, "w"))
            print("写入", out)
