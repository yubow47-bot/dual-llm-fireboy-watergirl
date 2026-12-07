"""“这一拍发生了什么”的如实描述（只说看到的，不解释）。

真局面（world.py）和手感的影子局面（foresee.run_macro）用的是这同一套：真跑时机关见闻里写的话，
就是手感里“照这样做下去会怎样”写的话。往内核里加了新机关，在这里加一处描述，两边都有。

有些事要和上一拍比才知道（平台开始动了、停住了，按钮是谁踩下去的），所以这是个带记性的“旁白”：
真局面一条命一个；影子局面每试一个动作新开一个，照试之前那一刻的样子起头（Narrator(g)）。
"""
import eyes
import kernel
from common import NAME, OTHER, SEEN, WHO


def _plat_moving(p):
    return eyes.plat_heading(p)[0] is not None


class Narrator:
    def __init__(self, g):
        """照 g 这一刻的样子起头：哪块平台在动、滑轮在不在动、按着的按钮是谁踩的。"""
        self.plat_moving = [_plat_moving(p) for p in g.platforms]
        self.hang_moving = [abs(pl["sides"][0]["body"].linearVelocity[1]) > 0.5 for pl in g.pulleys]
        self.presser = {i: self._on_button(g, bt) for i, bt in enumerate(g.buttons) if bt["down"]}

    @staticmethod
    def _on_button(g, bt):
        on = [w for w in WHO if abs(g.p[w]["x"] - bt["x"]) <= 1.0 and abs(g.p[w]["y"] - (bt["y"] - 0.3)) <= 1.0]
        return on[0] if on else None

    def describe(self, g, ev, people=None):
        """这一拍发生了什么。返回 (所有的事, 其中机关的反应)。
        每件事是一句话，或者 {人: 这个人眼里的说法, "by": 谁做的}（“你碰到……” / “小克碰到……”）。
        people：真局面才有（死了要说她那会儿手在做什么）；影子局面给 None。"""
        news, gad = [], []
        for e in ev:
            t = e["type"]
            if t == "death":
                w, by = e.get("who"), e.get("by", "")
                p = g.p[w]
                at = f"列 {p['x']:.0f} 行 {p['y']:.0f}"
                mine = f"你碰到{by}，死了（在 {at}）。两个人一起回到了入口。"
                if people and w in people:
                    om = people[w].open_macro
                    ago = f"，{(g.t - om['t0']) * 0.2:.1f} 秒前开始的" if om else ""
                    mine += f"\n你那会儿手在做：{people[w].cur.name}{ago}"
                news.append({w: mine, OTHER[w]: f"{SEEN[w]}碰到{by}，死了（在 {at}）。两个人一起回到了入口。", "by": w})
            elif t == "gem":
                w = e.get("who")
                news.append({w: f"你捡到{eyes.ONE[w]}。", OTHER[w]: f"{SEEN[w]}捡到{eyes.ONE[w]}。", "by": w})
            elif t == "lever":
                lv = g.levers[e["id"]]
                side = "右" if lv["lean"] > 0 else "左"
                w = e.get("who")
                where = eyes.lever_label(g, e["id"])
                if w in NAME:
                    item = {w: f"你碰到{where}，它倒向了{side}边。",
                            OTHER[w]: f"{SEEN[w]}碰到{where}，它倒向了{side}边。", "by": w}
                else:
                    item = f"{where}倒向了{side}边。"
                if item not in gad:          # 同一拍碰了两下只说一次
                    news.append(item)
                    gad.append(item)
            elif t == "button":
                i = e["id"]
                bt = g.buttons[i]
                where = f"按钮（列 {bt['x']:g} 行 {bt['y']:g}）"
                if e.get("down"):
                    w = self.presser[i] = self._on_button(g, bt)
                    item = ({w: f"你踩下了{where}。", OTHER[w]: f"{SEEN[w]}踩下了{where}。", "by": w} if w
                            else f"{where}被压下去了。")
                else:
                    w = self.presser.get(i)
                    item = ({w: f"你离开了{where}，它弹起来了。", OTHER[w]: f"{SEEN[w]}离开了{where}，它弹起来了。",
                             "by": w} if w else f"{where}弹起来了。")
                if item not in gad:
                    news.append(item)
                    gad.append(item)
        for i, p in enumerate(g.platforms):
            d, _rem = eyes.plat_heading(p)
            moving = d is not None
            if moving != self.plat_moving[i]:
                x, y = p["body"].position
                where = eyes.plat_label(g, i, now=True)
                item = f"{where}开始往{d}动了（现在在 行 {y:.0f}）。" if moving else f"{where}停住了（停在 行 {y:.0f}）。"
                if item not in gad:
                    news.append(item)
                    gad.append(item)
                self.plat_moving[i] = moving
        for i, pl in enumerate(g.pulleys):
            a, b = pl["sides"]
            vy = a["body"].linearVelocity[1]
            moving = abs(vy) > (0.1 if self.hang_moving[i] else 0.5)    # 起步要明显动起来，停要真停住（不然一抖一报）
            if moving != self.hang_moving[i]:
                if moving:
                    down, up = (a, b) if vy > 0 else (b, a)
                    item = (f"滑轮动了：{eyes.hang_name(down)} 那块平台开始往下，"
                            f"{eyes.hang_name(up)} 那块开始往上。")
                else:
                    item = f"滑轮停住了：两块平台停在 {eyes.hang_name(a)} 和 {eyes.hang_name(b)}。"
                if item not in gad:
                    news.append(item)
                    gad.append(item)
                self.hang_moving[i] = moving
        return news, gad


def said_by(item, who):
    """一件事在这个人眼里怎么说。"""
    return item.get(who, "") if isinstance(item, dict) else item


def done_by(item):
    """这件事是谁做的（人做的事才有；平台、滑轮自己动的没有）。"""
    return item.get("by") if isinstance(item, dict) else None
