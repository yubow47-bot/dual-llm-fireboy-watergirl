"""身体（执行器）：脑子点的步子，一拍拍按出来。身体不想、不挑，只照做和报事实。

参考 HLA（arXiv 2312.15224）的 Executor：去哪儿、什么时候做，是脑子定的；身体负责“怎么过去”。
  - 去哪儿（GoTo）：身体自己找路——照真物理试好一条按法（foresee.plan_many），再一拍拍按出来。
    像人的手艺：试的范围有限（foresee.SKILL_BEATS / SKILL_ALL），想不出走法的地方去不了；
    找路时队友照她现在这个动作接着做；真走起来和想的不一样（她改了主意、撞上了、平台走了），身体当拍从当下重找
    （play.py，common.FIX_MAX 次以内）；暂时找不到就原地等（wait_for），每隔几拍再试，能去了马上去。
    到了就站着：站在平台上跟着平台走，站在按钮上一直压着。拿书/饭团要落了地才算到。
  - 走、跳、空中按、停、等：照字面按，不刹车、不躲危险；在离坑太远的地方起跳，照样掉下去。

每个动作：
  keys(p)          这一拍按哪些键（p 是 kernel 的 g.p[who]）
  after(p, g, who) 这一拍跑完后看一眼：做完了返回 (怎么结束的, 是不是意外)，没做完返回 None
做完以后 keys() 还会返回最后一拍的键：出了意外，人要过一拍（0.2 秒）才反应过来，手指还按着。
"""
import eyes
import kernel
from common import OTHER, SEEN

CAP = 25                 # 一个动作最多连着做 5 秒，然后再看一眼
SIDE = {"R": "右", "L": "左"}
TILE = {"5": "水", "51": "水", "52": "水", "6": "岩浆", "61": "岩浆", "62": "岩浆",
        "7": "毒池", "71": "毒池", "72": "毒池"}


def under(g, who):
    p = g.p[who]
    c, r = kernel._cell(p["x"]), kernel._cell(p["y"]) + 1
    t = g.grid[r][c] if 0 <= r < g.h and 0 <= c < g.w else "1"
    return TILE.get(t, "地面")


def where(p):
    return f"列 {p['x']:.1f} 行 {p['y']:.1f}"


class Macro:
    name = ""
    surprise_on_fall = True       # 走着走着脚下空了算意外（跳不算）
    cap = CAP                     # 连着做这么多拍就交还

    def __init__(self):
        self.i = 0                # 已经做了几拍
        self.done = None          # (怎么结束的, 是不是意外)
        self.last = set()
        self.was_ground = None

    def _keys(self, p):
        return set()

    def keys(self, p):
        if self.done is None:
            self.last = self._keys(p)
        return set(self.last)

    def _after(self, p, g, who):
        return None

    def after(self, p, g, who):
        if self.done is not None:
            return None
        self.i += 1
        r = None
        if self.surprise_on_fall and self.was_ground and not p["ground"]:
            r = (f"脚下空了，在往下掉（{where(p)}）", True)
        if r is None:
            r = self._after(p, g, who)
        if r is None and self.i >= self.cap:
            r = (f"已经做了 {CAP * 0.2:.0f} 秒，到了 {where(p)}", False)
        self.was_ground = p["ground"]
        self.done = r
        return r

    def start(self, p):
        self.was_ground = p["ground"]
        return self


class Walk(Macro):
    """往左/右走（到第 N 列，或一直走）。到了那一列就交还，不松手不刹车。"""

    def __init__(self, d, to=None, label=""):
        super().__init__()
        self.d, self.to = d, to
        self.still = 0
        self.name = (f"往{SIDE[d]}走到列 {to:g}{label}" if to is not None else f"往{SIDE[d]}一直走")

    def _keys(self, p):
        return {self.d}

    def _after(self, p, g, who):
        if self.to is not None and (p["x"] >= self.to - 0.1 if self.d == "R" else p["x"] <= self.to + 0.1):
            return (f"到了列 {self.to:g}（{where(p)}，横速 {p['vx']:+.1f}，还按着{SIDE[self.d]}）", False)
        if p["ground"] and abs(p["vx"]) < 0.1:
            self.still += 1
            if self.still >= 2:
                return (f"走不动了，停在 {where(p)}", self.to is not None)
        else:
            self.still = 0
        return None


class Jump(Macro):
    """起跳：原地 / 往左 / 往右；空中一直按着方向，或按 air 拍后松手。落地才算做完。"""
    surprise_on_fall = False

    def __init__(self, d=None, air=None):
        super().__init__()
        self.d, self.air = d, air
        self.left = False
        if d is None:
            self.name = "原地起跳"
        else:
            self.name = f"往{SIDE[d]}起跳，" + (f"空中一直按{SIDE[d]}" if air is None else
                                              f"空中按{SIDE[d]} {air * 0.2:.1f} 秒后松手")

    def _keys(self, p):
        k = set()
        if self.i == 0:
            k.add("J")
        if self.d and (self.air is None or self.i < self.air):
            k.add(self.d)
        return k

    def _after(self, p, g, who):
        if not p["ground"]:
            self.left = True
        elif self.left:
            return (f"落地 {where(p)}（{under(g, who)}）", False)
        elif self.i >= 2:
            return (f"没跳起来，还在 {where(p)}", True)
        return None


class Air(Macro):
    """人在空中时：空中按左 / 按右 / 松手，直到落地。"""
    surprise_on_fall = False

    def __init__(self, d=None):
        super().__init__()
        self.d = d
        self.name = f"空中按{SIDE[d]}" if d else "空中松手"

    def _keys(self, p):
        return {self.d} if self.d else set()

    def _after(self, p, g, who):
        if p["ground"]:
            return (f"落地 {where(p)}（{under(g, who)}）", False)
        return None


class Stop(Macro):
    """松开所有键，滑到停住为止（惯性滑多远算多远）。"""
    name = "停住（松开所有键）"

    def _after(self, p, g, who):
        if p["ground"] and abs(p["vx"]) < 0.1:
            return (f"停住了，在 {where(p)}", False)
        return None


class Wait(Macro):
    """站着等几秒，或者站着不动（一直站到脑子点了别的；10 秒记一笔）。"""
    cap = CAP * 2

    def __init__(self, beats=None):
        super().__init__()
        self.n = beats
        self.name = f"站着等 {beats * 0.2:.0f} 秒" if beats else "站着不动"

    def _after(self, p, g, who):
        if self.n and self.i >= self.n:
            return (f"等了 {self.n * 0.2:.0f} 秒，在 {where(p)}", False)
        if not self.n and self.i >= CAP * 2:
            return (f"站了 {CAP * 0.4:.0f} 秒，在 {where(p)}", False)
        return None


class WaitUntil(Macro):
    """条件等待：一直站着，直到对方说话 / 平台停稳 / 队友移动到位，或超时。"""
    cap = 42

    def __init__(self, kind="any", max_beats=40):
        super().__init__()
        self.kind = kind
        self.max_beats = max_beats
        self.cap = max_beats + 2
        sec = f"{max_beats * 0.2:.0f}"
        names = {
            "any": f"原地守候（等对方说话/平台停稳/队友动向，最多等 {sec} 秒）",
            "speak": f"原地等对方说话（最多等 {sec} 秒）",
            "platform": f"原地等平台停稳（最多等 {sec} 秒）",
            "mate_move": f"原地等队友移动到位（最多等 {sec} 秒）",
        }
        self.name = names.get(kind, f"原地守候（最多等 {sec} 秒）")
        self._obs_init = False
        self._mx0 = self._my0 = None
        self._plat_pos0 = None
        self._plat_moved = False

    def wake(self, reason):
        if self.done is None:
            self.done = (reason, False)
            return True
        return False

    def start(self, p):
        super().start(p)
        self._obs_init = False
        self._mx0 = self._my0 = None
        self._plat_pos0 = None
        self._plat_moved = False
        return self

    def _observe_init(self, g, who):
        o = g.p[OTHER[who]]
        self._mx0, self._my0 = o["x"], o["y"]
        self._plat_pos0 = [tuple(pl["body"].position) for pl in g.platforms]
        self._plat_moved = any(eyes.plat_heading(pl)[0] is not None for pl in g.platforms)
        self._obs_init = True

    def _after(self, p, g, who):
        if not self._obs_init:
            self._observe_init(g, who)
        if self.kind in ("any", "platform"):
            moving_now = any(eyes.plat_heading(pl)[0] is not None for pl in g.platforms)
            if moving_now:
                self._plat_moved = True
            elif not self._plat_moved and self._plat_pos0 is not None:
                for pl, (px0, py0) in zip(g.platforms, self._plat_pos0):
                    px, py = pl["body"].position
                    if abs(px - px0) + abs(py - py0) > 0.5:
                        self._plat_moved = True
                        break
            if self._plat_moved and g.platforms and not moving_now:
                return ("平台已停稳，在 " + where(p), False)
        if self.kind in ("any", "mate_move"):
            o = g.p[OTHER[who]]
            mx, my = o["x"], o["y"]
            if (abs(mx - self._mx0) >= 3.0 or abs(my - self._my0) >= 2.0) and o["ground"]:
                return (f"{SEEN[OTHER[who]]}已移动到新位置（列 {mx:.1f} 行 {my:.1f}）", False)
        if self.i >= self.max_beats:
            return (f"守候满 {self.max_beats * 0.2:.0f} 秒，在 {where(p)}", False)
        return None


def idle(p):
    """开局 / 回到入口时身体的“动作”：什么都没在做（菜单里不出现“接着刚才的”）。"""
    m = Wait(None).start(p)
    m.done = ("刚开始", False)
    return m


class Goal:
    """“去哪儿”：一样东西或一块地方。只认眼睛看得见的（位置都从当前局面现取，影子局面里也能用）。"""
    name = ""

    def point(self, g, who):
        raise NotImplementedError

    def done(self, g, who):
        raise NotImplementedError

    def dist(self, g, who):
        p = g.p[who]
        x, y = self.point(g, who)
        return abs(p["x"] - x) + abs(p["y"] - y)


class Gem(Goal):
    def __init__(self, who, pos):
        self.pos = tuple(pos)
        self.name = f"去拿{eyes.ITEM[who]}（列 {pos[0]} 行 {pos[1]}）"

    def point(self, g, who):
        return self.pos

    def done(self, g, who):
        """捡到了、而且落了地才算（在半空捡到还往池子里掉，不算做完）。"""
        return g.p[who]["ground"] and not any(f.userData["gem"] == who and tuple(f.userData["pos"]) == self.pos
                                             for f in g.gem_fix)


class Spot(Goal):
    """站到某个东西旁边 / 上面：脚踩着地，离它左右 dx、上下 dy 以内。"""

    def __init__(self, name, x, y, dx, dy):
        self.name, self.x, self.y, self.dx, self.dy = name, x, y, dx, dy

    def point(self, g, who):
        return self.x, self.y

    def done(self, g, who):
        p = g.p[who]
        return p["ground"] and abs(p["x"] - self.x) <= self.dx and abs(p["y"] - self.y) <= self.dy


class Floor(Goal):
    """一块地：第 r 行、第 a–b 列能站人的地方。"""

    def __init__(self, r, a, b):
        self.r, self.a, self.b = r, a, b
        self.name = f"去 行 {r} 列 {a}–{b} 那块地" if a != b else f"去 行 {r} 列 {a} 那块地"

    def point(self, g, who):
        return min(max(g.p[who]["x"], self.a), self.b), self.r - 0.3

    def done(self, g, who):
        p = g.p[who]
        return p["ground"] and self.a - 0.5 <= p["x"] <= self.b + 0.5 and abs(p["y"] - (self.r - 0.3)) < 0.6


class Lever(Goal):
    """把拉杆推向左 / 右：撞到它倒向那边，且人着地站稳（横速<2）、松开跳键就算做完，人站在拉杆上也行（触发区只用来报“顺路碰过拉杆”；身体自己找怎么撞：走过去、跳过去都行）。
    起因：原来只有“去拉杆旁边”，或一撞倒就停在触发区里，下一个动作一起步就把拉杆撞回去（run_20261127_134348 第 449→456 拍）。"""

    def __init__(self, i, g, side):
        lv = g.levers[i]
        self.lever, self.side, self.x, self.y = i, side, lv["x"], lv["y"]
        self.name = f"把{eyes.lever_label(g, i)}推向{'右' if side > 0 else '左'}"

    def point(self, g, who):
        return self.x, self.y - 0.3

    def done(self, g, who):
        lv = g.levers[self.lever]
        p = g.p[who]
        ch = g.chars[who]
        if lv["lean"] != self.side or not p["ground"] or abs(ch["body"].linearVelocity[0]) >= 2 or ch["jump_held"]:
            return False
        return True


class Mate(Goal):
    def __init__(self, who):
        self.o = OTHER[who]
        self.name = f"去{SEEN[self.o]}身边"

    def point(self, g, who):
        q = g.p[self.o]
        return q["x"], q["y"]

    def done(self, g, who):
        p, q = g.p[who], g.p[self.o]
        return p["ground"] and abs(p["x"] - q["x"]) <= 1.5 and abs(p["y"] - q["y"]) <= 1.2


class Plat(Goal):
    """站到会动的平台上（平台在哪现取：它在动，目标跟着动）。"""

    def __init__(self, i, g):
        self.i = i
        pl = g.platforms[i]
        self.name = f"站到{eyes.plat_label(g, i, now=True)}上"

    def point(self, g, who):
        x, y = g.platforms[self.i]["body"].position
        return x, y - 0.9

    def done(self, g, who):
        pl = g.platforms[self.i]
        x, y = pl["body"].position
        p = g.p[who]
        return p["ground"] and abs(p["x"] - x) <= pl["hw"] and 0.3 < y - p["y"] < 1.4


class Hang(Goal):
    """站到吊在滑轮上的平台上（平台在哪现取：它会被压下去、被拉上来）。"""

    def __init__(self, i, j, g):
        self.i, self.j = i, j
        self.name = f"站到吊在滑轮上的平台上（现在在 {eyes.hang_name(self._s(g))}）"

    def _s(self, g):
        return g.pulleys[self.i]["sides"][self.j]

    def point(self, g, who):
        x, y = self._s(g)["body"].position
        return x, y - 0.9

    def done(self, g, who):
        s = self._s(g)
        x, y = s["body"].position
        p = g.p[who]
        return p["ground"] and abs(p["x"] - x) <= s["hw"] and 0.3 < y - p["y"] < 1.4


class Box(Goal):
    def __init__(self, i, g):
        self.i = i
        x, y = g.boxes[i]["body"].position
        self.name = f"去箱子旁边（现在在 列 {x:.0f} 行 {y:.0f}）"

    def point(self, g, who):
        return tuple(g.boxes[self.i]["body"].position)

    def done(self, g, who):
        x, y = g.boxes[self.i]["body"].position
        p = g.p[who]
        return p["ground"] and abs(p["x"] - x) <= 2.0 and abs(p["y"] - y) <= 1.5


def floors(g):
    """地图上不动的地：每一行里，脚下是实心、身子那格是空的连续几列（不算池子上面、斜坡）。"""
    if getattr(g, "_floors", None) is None:
        out = []
        for r in range(1, g.h - 1):
            a = None
            for c in range(g.w + 1):
                ok = (c < g.w and g.grid[r][c] in ("0", "bd", "rd", "gr") and g.grid[r + 1][c] == "1")
                if ok and a is None:
                    a = c
                if not ok and a is not None:
                    out.append((r, a, c - 1))
                    a = None
        g._floors = out
    return g._floors


def goals(g, who):
    """这一刻能“去”的地方：自己的书/饭团、拉杆、按钮、会动的平台、箱子、自己的门、队友身边，
    和地图上能站的地（同屏，整张图都看得见）。已经在那儿了的不算（不然菜单里有个“0.2 秒到了”，
    第 23 局小克的手连着 5 次挑了已经站着的“去拉杆旁边”，每走一下拉杆就被撞一下）。"""
    out = [Gem(who, f.userData["pos"]) for f in g.gem_fix if f.userData["gem"] == who]
    out += [Lever(i, g, side) for i in range(len(g.levers)) for side in (-1, 1)
            if g.levers[i]["lean"] != side]   # 已经倒向那边的不列
    for bt in g.buttons:
        out.append(Spot(f"站到按钮（列 {bt['x']:g} 行 {bt['y']:g}）上", bt["x"], bt["y"] - 0.3, 0.6, 0.8))
    out += [Plat(i, g) for i in range(len(g.platforms))]
    out += [Hang(i, j, g) for i, pl in enumerate(g.pulleys) for j in range(2)]
    out += [Box(i, g) for i in range(len(g.boxes))]
    d = g.doors[who]
    out.append(Spot(f"去你的门（{'红' if who == 'fire' else '蓝'}门，列 {d['x']:g} 行 {d['y']:g}）",
                    d["x"], d["y"] + 0.2, 0.6, 0.8))
    out.append(Mate(who))
    out += [Floor(r, a, b) for r, a, b in floors(g)]
    return [q for q in out if not q.done(g, who)]


class GoTo(Macro):
    """去哪儿：身体自己找路过去（照真物理试好一条按法，再一拍拍按出来）。
    像人的手艺：看得见、几下能跳到的地方一下就过去；路上和想的不一样（被撞、平台没算准）就从当下重找（refit）；
    暂时去不了就原地等（wait_for），能去了马上去。"""
    surprise_on_fall = False

    def __init__(self, goal):
        super().__init__()
        self.goal = goal
        self.name = goal.name
        self.plan = None
        self.fixes = 0            # 走岔了、顺手重新找路的次数
        self.waiting = False      # 暂时去不了，原地等着
        self._y0 = None
        self._leans0 = None
        self._leans_prev = None
        self._plats_used = []
        self._bumped_levers = []

    def start(self, p):
        super().start(p)
        self._y0 = p["y"]
        self._leans0 = None
        self._leans_prev = None
        self._plats_used = []
        self._bumped_levers = []
        return self

    def _observe_init(self, g, who):
        self._y0 = g.p[who]["y"]
        leans = [lv["lean"] for lv in g.levers]
        self._leans0 = list(leans)
        self._leans_prev = list(leans)

    def _record_step(self, p, g, who):
        if self._y0 is None:
            self._y0 = p["y"]
        leans = [lv["lean"] for lv in g.levers]
        if self._leans0 is None:
            self._leans0 = list(leans)
            self._leans_prev = list(leans)
        if p["ground"]:
            seen_keys = {k for k, _ in self._plats_used}
            for i, pl in enumerate(g.platforms):
                k = ("plat", i)
                if k in seen_keys:
                    continue
                px, py = pl["body"].position
                if abs(p["x"] - px) <= pl["hw"] + 0.3 and 0.3 < py - p["y"] < 1.5:
                    self._plats_used.append((k, f"行 {round(py)} 平台"))
                    seen_keys.add(k)
            for i, pl in enumerate(g.pulleys):
                for j, s in enumerate(pl["sides"]):
                    k = ("pulley", i, j)
                    if k in seen_keys:
                        continue
                    px, py = s["body"].position
                    if abs(p["x"] - px) <= s["hw"] + 0.3 and 0.3 < py - p["y"] < 1.5:
                        self._plats_used.append((k, f"行 {round(py)} 滑轮平台"))
                        seen_keys.add(k)
        target_lever = self.goal.lever if isinstance(self.goal, Lever) else None
        bumped_ids = {idx for idx, _x, _y in self._bumped_levers}
        for i, lv in enumerate(g.levers):
            if i == target_lever or i in bumped_ids:
                continue
            if lv["lean"] != self._leans_prev[i] and lv.get("by") == who:   # 只算她自己碰倒的（队友、箱子碰的不算）
                self._bumped_levers.append((i, lv["x"], lv["y"]))
                bumped_ids.add(i)
        self._leans_prev = leans

    def _summary(self, p, g):
        notes = []
        plats = list(self._plats_used)
        if isinstance(self.goal, Plat):
            plats = [(k, lbl) for k, lbl in plats if k != ("plat", self.goal.i)]
        elif isinstance(self.goal, Hang):
            plats = [(k, lbl) for k, lbl in plats if k != ("pulley", self.goal.i, self.goal.j)]
        dy = p["y"] - (self._y0 if self._y0 is not None else p["y"])
        if plats:
            plat_str = "、".join(lbl for _, lbl in plats)
            if dy <= -1.5:
                notes.append(f"借{plat_str}上去")
            elif dy >= 1.5:
                notes.append(f"借{plat_str}下去")
            else:
                notes.append(f"经过{plat_str}")
        elif abs(dy) >= 2.0 and self._y0 is not None:
            r0, r1 = round(self._y0), round(p["y"])
            if r0 != r1:
                notes.append(f"从行 {r0} {'上' if r1 < r0 else '下'}到行 {r1}")
        changed, touched_back = [], []
        for i, x, y in self._bumped_levers:
            if self._leans0 is not None and g.levers[i]["lean"] != self._leans0[i]:
                changed.append((i, x, y, g.levers[i]["lean"]))
            else:
                touched_back.append((i, x, y))
        for i, _x, _y, lean in changed:
            side = "右" if lean > 0 else "左"
            notes.append(f"⚠顺路碰了{eyes.lever_label(g, i)}，被撞向{side}")
        for i, _x, _y in touched_back:
            notes.append(f"⚠顺路碰过{eyes.lever_label(g, i)}，又撞回原向")
        if notes:
            return f"到了（{where(p)}；{'，'.join(notes)}）"
        return f"到了（{where(p)}）"

    def set_plan(self, plan):
        """身体找好的走法（foresee.plan_many）：[(这拍按的键, 按完后的列, 行)…]；None = 想不出走法。"""
        self.plan = plan
        if plan is not None:
            self.cap = len(plan) + 2
        return self

    def refit(self, plan):
        """走岔了，从现在这里换一条新走法接着去（同一个动作，不用手重新挑）。"""
        self.plan, self.i, self.done = plan, 0, None
        self.cap = len(plan) + 2
        self.fixes += 1
        self.waiting = False
        return self

    def wait_for(self):
        """暂时去不了：原地站着等，等能去了再走（play.py 每隔几拍再试一次）。"""
        self.plan, self.i, self.done = None, 0, None
        self.cap = 10 ** 9
        self.waiting = True
        return self

    def _keys(self, p):
        if self.plan and self.i < len(self.plan):
            return set(self.plan[self.i][0])
        return set()

    def _after(self, p, g, who):
        self._record_step(p, g, who)
        if self.goal.done(g, who):
            return (self._summary(p, g), False)
        if self.waiting:
            return None
        if not self.plan:
            return ("想不出怎么去，没动", True)
        k = self.i - 1
        if k < len(self.plan):
            _, x, y = self.plan[k]
            if abs(p["x"] - x) + abs(p["y"] - y) > 0.5:
                return (f"路上和想的不一样，走岔了（{where(p)}）", True)
        if self.i >= len(self.plan):
            return (f"照想好的走完了，还没到（{where(p)}）", True)
        return None


def advance(c, p, g, who, replan, t, retry_beats, fix_max):
    """这一拍跑完，身体看一眼手上的动作 c（真跑 play.Run.body_after 和推演 imagine.rehearse 用的是这同一段）：
    “去哪儿”暂时去不了、原地等着的，每 retry_beats 拍再找一次路；做完了没有（c.after）；
    “去哪儿”走岔了，fix_max 次以内当拍从当下重找（找不到就原地等，能去了马上去）。
    replan(goal) -> 新走法或 None。返回 (怎么结束的或 None, 这回是第几次重找或 0, 要报给脑子的话或 "")。"""
    if isinstance(c, GoTo) and c.waiting and c.done is None and t % retry_beats == 0:
        plan = replan(c.goal)
        if plan is not None:
            c.refit(plan)
    end = c.after(p, g, who)
    refit, note = 0, ""
    if end and end[1] and isinstance(c, GoTo) and c.fixes < fix_max:
        plan = replan(c.goal)
        refit = c.fixes + 1
        if plan is not None:               # 走岔了：从现在这里换条走法接着去
            c.refit(plan)
        else:                              # 现在去不了了：原地等着
            c.wait_for()
            note = f"「{c.name}」走到一半去不了了（{end[0]}），身体原地等着，能去了马上去。"
        end = None
    return end, refit, note


def key_of(m):
    """菜单里的一个动作“是哪一个”。名字里写着平台现在在哪（会变），key 不变：脑子几秒前点的那一项，现在还认得出来。"""
    if isinstance(m, GoTo):
        q = m.goal
        ident = {Gem: lambda: q.pos, Floor: lambda: (q.r, q.a, q.b), Plat: lambda: q.i, Box: lambda: q.i,
                 Hang: lambda: (q.i, q.j)}.get(type(q), lambda: q.name)()
        return ("go", type(q).__name__, ident)
    return ("do", m.name)


def menu(g, who, cur=None):
    """脑子这一刻能点的动作（还没算手感，“去哪儿”的走法也还没找）。cur：被打断、还没做完的动作，放第一个。"""
    p = g.p[who]
    out = []
    if cur is not None and cur.done is None:
        out.append(("接着刚才的：" + cur.name, cur))
    if not p["ground"]:
        out += [(m.name, m) for m in (Air("R"), Air("L"), Air(None))]
        return out
    out += [(m.name, m) for m in (GoTo(q) for q in goals(g, who))]
    for m in (Walk("R"), Walk("L"), Jump(None), Jump("R"), Jump("R", 2), Jump("L"), Jump("L", 2)):
        out.append((m.name, m))
    if abs(p["vx"]) >= 0.1:
        out.append((Stop.name, Stop()))
    out += [(m.name, m) for m in (WaitUntil("any", 40), Wait(5), Wait(None))]
    for _, m in out:
        if m is not cur:
            m.start(p)
            if isinstance(m, (GoTo, WaitUntil)):
                m._observe_init(g, who)
    return out
