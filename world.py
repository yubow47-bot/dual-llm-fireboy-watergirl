"""世界：真局面（kernel）、跟着它走的影子局面（foresee.Seer，手感和找路用）、墙上的字，
和“这一拍发生了什么”的如实描述（只说看到的，不解释）。"""
import json
import os

import foresee
import imagine
import kernel
import narrate
from common import HERE, WHO


class World:
    def __init__(self, level):
        self.level = level
        tp = os.path.join(HERE, "关卡", f"texts_{level.replace(':', '_')}.json")
        self.wall_texts = json.load(open(tp, encoding="utf-8"))["texts"] if os.path.exists(tp) else []
        self.seer = None
        self.new_life(0)

    def new_life(self, t):
        """开局、回到入口：关卡重新摆好，时间接着算。"""
        self.st = kernel.load(self.level)
        self.st.beat({})                 # 先落一拍，两个人站到地上
        self.st.t, self.st.steps, self.st.over = t, 0, None
        self.st._publish()
        if self.seer is None:
            self.seer = foresee.Seer(self.level)      # 手感预判用的影子局面
        self.seer.reset()
        self.fs = {}                         # 这一拍算好的手感菜单
        self.cant = {}                       # 这一拍身体想不出走法的“去哪儿”
        self.imagined = {}                   # “想一想”算过的：同一个局面、同一句话直接沿用
        self.narr = narrate.Narrator(self.st)  # “这一拍发生了什么”的旁白（记着平台在不在动、按钮是谁踩的）
        self.gadget_now = []                 # 这一拍机关的反应（进机关见闻）

    def beat(self, keys, frames=None):
        """真局面和影子一起走一拍。"""
        ev = self.st.beat(keys, frames)
        self.seer.follow(keys)
        return ev

    # ---------- 眼 ----------
    def wall(self):
        """原版关卡里墙上的提示字：有人走近才显示，显示了两个人都看得见。"""
        return [t for t in self.wall_texts
                if any(abs(self.st.p[w]["x"] - t["col"]) <= t["near_cols"] and
                       abs(self.st.p[w]["y"] - t["row"]) <= t["near_rows"] for w in WHO)]

    def wall_text(self):
        ws = self.wall()
        return "\n".join(f"列 {t['col']:g} 行 {t['row']:g} 附近写着：{t['text']}" for t in ws)

    # ---------- 手感 ----------
    def foresight(self, who, cur, other_cur):
        """手感菜单：这一刻能选的宏动作，各自做下去会怎样（队友照她现在这个动作接着做，做完就站着）。
        同一拍只算一次。"""
        if who not in self.fs:
            self.fs[who], self.cant[who] = self.seer.macro_menu(self.st, who, cur, other_cur, narr=self.narr)
        return self.fs[who]

    def stand(self, who, other_cur):
        """从这一刻起站着不动 3 秒会怎样（身体转入原地等时看一眼）。"""
        return self.seer.stand(self.st, who, other_cur)

    def whole(self, who, other_cur):
        """身体把从这里出发的走法全试一遍的结果（脑子看）：(到得了的, 到不了的) 或 None（没试完）。"""
        return self.seer.whole(self.st, who, other_cur)

    def imagine(self, who, q, curs):
        """想一想（imagine.py）：一句“要是”或一串动作，在影子里过一遍。curs = 两个人手上正在做的动作。
        返回给脑子看的一段话。同一个局面、同一句、手上做着同样的事，直接沿用。"""
        self.seer._align(self.st)
        key = (who, imagine.text_of(q), foresee.Seer._coarse_key(self.seer.g, who, None),
               tuple(c.name for c in curs.values()))
        if key not in self.imagined:
            if len(self.imagined) > 200:
                self.imagined.clear()
            self.imagined[key] = imagine.answer(self.seer, self.st, who, q, curs)
        return self.imagined[key]

    # ---------- 发生了什么（如实说，不解释；说法在 narrate.py，手感也用它） ----------
    def describe(self, ev, people):
        """这一拍发生了什么，如实说。机关的反应另外记进 self.gadget_now（play.py 记进各人的机关见闻）。"""
        news, self.gadget_now = self.narr.describe(self.st, ev, people)
        return news
