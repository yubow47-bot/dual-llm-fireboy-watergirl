"""预判线：人起跳前脑子里那条抛物线。

内核是确定性的。我们养一个“影子局面”，每拍跟真局面按一样的键；要预判时先存档，
试几种按法往后跑最多 3 秒，看会落在哪、会不会死，每试完一种就读档。真局面一下都不碰。
存档读档会让影子和真局面有极小的偏差，偏了就从入口重放一遍对齐。
说的是“照这样按住不放会怎样”，不替她选。
队友照她现在这样接着动（继续按她上一拍按着的键），平台、箱子等照真物理走。
试跑时队友不会真死（只记下她会出事），这样她出事不会盖掉你自己的结果；她自己会怎样另算一行。
"""
import copy
import heapq

import kernel
import eyes
import macro as mc
import narrate
from common import OTHER, SEEN

OPTIONS = [("→", {"R"}), ("→↑", {"R", "J"}), ("←", {"L"}), ("←↑", {"L", "J"}), ("↑", {"J"}), ("站着", set())]
HORIZON = 15              # 最多往后看 15 拍 = 3 秒
DRIFT = 0.02              # 影子和真局面差超过这么多格，就重放对齐


def fork(level, life):
    g = kernel.load(level)
    g.keep_pre = True
    g.beat({})
    g.t, g.steps, g.over = 0, 0, None
    g._publish()
    for keys in life:
        g.beat(keys)
    return g


def save(g):
    """存档（存什么、怎么读回来都在内核里：kernel.Game.snapshot / restore）。"""
    return g.snapshot()


def load(g, snap):
    g.restore(snap)


def _under(g, who):
    p = g.p[who]
    c, r = kernel._cell(p["x"]), kernel._cell(p["y"]) + 1
    t = g.grid[r][c] if 0 <= r < g.h and 0 <= c < g.w else "1"
    return {"5": "水", "51": "水", "52": "水", "6": "岩浆", "61": "岩浆", "62": "岩浆",
            "7": "毒", "71": "毒", "72": "毒"}.get(t, "地面")


def _join(marks):
    """一路上的时刻。太长就省掉中间的过程（落地），开头和结局一定留着；中间的事（世界变了、捡到东西）不省。
    marks 里每项是一句话，或者 (一句话, True) 表示是件事。省掉的地方各写一个“…”，先后不乱。"""
    if len(marks) > 4:
        mid = []
        for m in marks[2:-2]:
            if isinstance(m, tuple):
                mid.append(m)
            elif not mid or mid[-1] != "…":
                mid.append("…")
        marks = marks[:2] + mid + marks[-2:]
    return " → ".join(m[0] if isinstance(m, tuple) else m for m in marks)


def _try(g, who, keys, other_keys, jump_on_land=False, other_jl=False, spare=True):
    """照这个按法往后跑，把一路上的要紧时刻都说出来：每次落地、死、停住、捡钻。
    jump_on_land：在空中先只按方向，一落地那一拍再按 ↑（人常这么干）。
    队友照她现在这样接着动（other_keys；other_jl = 她也是“落地就跳”）；她在试跑里不会真死。"""
    other = OTHER[who]
    g.spare = {other} if spare else ()
    o_dead = ""

    def done(text):
        return text + (f"（但{o_dead}，真玩到那时两个人就回入口了）" if o_dead else "")

    try:
        air = not g.p[who]["ground"]
        o_air = not g.p[other]["ground"]
        still = 0
        x0, y0 = g.p[who]["x"], g.p[who]["y"]
        marks = []
        landed_jump_done = o_jump_done = False
        for i in range(1, HORIZON + 1):
            k = set(keys)
            if jump_on_land and not landed_jump_done and not air and i > 1:
                k.add("J")
                landed_jump_done = True
            ok = set(other_keys)
            if other_jl and not o_jump_done and not o_air and i > 1:
                ok.add("J")
                o_jump_done = True
            ev = g.beat({who: k, other: ok})
            o_air = not g.p[other]["ground"]
            sec = f"{i * 0.2:.1f} 秒"
            p = g.p[who]
            for e in ev:
                if e["type"] == "gem" and e.get("who") == who:
                    marks.append(f"{sec}捡到{eyes.ONE[who]}")
                if e["type"] == "spared" and e.get("who") == other and not o_dead:
                    o_dead = f"{sec}时{SEEN[other]}会掉进{e.get('by', '')}"
                if e["type"] == "death" and e.get("who") == who:
                    marks.append(f"{sec}掉进{e.get('by', '')}，死（列 {p['x']:.1f}）")
                    return done(_join(marks))
                if e["type"] == "death":            # 不开“队友不会死”时（对照检查）
                    marks.append(f"{sec}{SEEN[other]}先出事了")
                    return _join(marks)
                if e["type"] == "win":
                    marks.append(f"{sec}过关")
                    return done(_join(marks))
            if not p["ground"]:
                air = True
            elif air:
                air = False
                marks.append(f"{sec}落地 列 {p['x']:.1f} 行 {p['y']:.1f}（{_under(g, who)}）")
            if p["ground"] and abs(p["vx"]) < 0.1 and abs(p["vy"]) < 0.1:   # 站在走动的平台上不算停住
                still += 1
                if still >= 2:
                    if abs(p["x"] - x0) < 0.2 and abs(p["y"] - y0) < 0.2 and not marks:
                        return done("原地不动")
                    marks.append(f"{sec}停在 列 {p['x']:.1f} 行 {p['y']:.1f}"
                                 f"（{'撞到东西' if keys - {'J'} else '自己停住'}）")
                    return done(_join(marks))
            else:
                still = 0
        p = g.p[who]
        marks.append(f"3 秒后在 列 {p['x']:.1f} 行 {p['y']:.1f}{'，还在空中' if not p['ground'] else '，一路没事'}")
        return done(_join(marks))
    finally:
        g.spare = ()


REACT = 1                 # 出了意外，手指照原样再按这么多拍才换动作（play.REACT 也用它）


def mate_keys(o, p):
    """推演里队友这一拍按什么，照真局面的规矩：动作没做完照做；出了意外结束的，手指照原样再按 REACT 拍
    （她要过一拍才反应过来）；照计划做完的，马上换下一个——换什么看不到，当她站着。"""
    if o is None:
        return set()
    if o.done is None:
        return o.keys(p)
    if o.done[1] and getattr(o, "_tail", 0) < REACT:
        o._tail = getattr(o, "_tail", 0) + 1
        return set(o.last)
    return set()


QUIET_BEATS = 2           # 站着不动也会在差不多同一时候（前后 0.4 秒内）看到的，不算这个动作带来的


TAIL = 3                  # 做完 / 到达以后松开键再看 3 拍（0.6 秒）会不会死


def _died(ev, who):
    """这一拍 who 死了没有：死在哪种池子里（没死返回 None）。"""
    return next((e.get("by", "") for e in ev if e["type"] == "death" and e.get("who") == who), None)


def _safe_after(g, who, om):
    """从 g 的这一刻起松开所有键再过 TAIL 拍，who 还活着没有。g 和队友动作 om 都不动（存档读回、复制一份）。"""
    other = OTHER[who]
    snap = save(g)
    o = copy.deepcopy(om)
    try:
        for _ in range(TAIL):
            ev = g.beat({who: set(), other: mate_keys(o, g.p[other])})
            if o is not None:
                o.after(g.p[other], g, other)
            if _died(ev, who) is not None:
                return False
        return True
    finally:
        load(g, snap)


def run_macro(g, who, mine, other_m, spare=True, horizon=HORIZON, quiet=None, heard=None, narr=None):
    """手感（宏动作版）：照这个动作做下去会怎样，一直看到它做完（最多 3 秒）。
    队友照她现在这个动作接着做，做完就站着（mate_keys）；她在试跑里不会真死（spare），只记下她会出事。
    mine / other_m 都会先复制一份，不动真的。和真局面用的是同一套 keys()/after()，所以说的就是真会发生的。
    世界怎么变了（拉杆倒了、按钮踩下了、平台开始动了……）用真跑的同一套话说（narrate.py），
    只说和“站着不动”不一样的（quiet：站着不动也会看到的那些 {话: [第几拍…]}，见 still_news），
    也不说她做了什么（真人看不到队友的将来；她做的事带来的平台变化照说，那是看得见的世界）。
    heard：给一个列表，就把看到的每句世界变化和第几拍都记进去（still_news 用）。
    narr：真局面的旁白（记着平台、滑轮在不在动，按钮是谁踩的），影子从它接着说；不给就照眼前的样子起头。"""
    other = OTHER[who]
    mine = copy.deepcopy(mine)
    other_m = copy.deepcopy(other_m) if other_m is not None else None
    g.spare = {other} if spare else ()
    o_dead = ""

    def done(text):
        return text + (f"（但{o_dead}，真玩到那时两个人就回入口了）" if o_dead else "")

    try:
        air = not g.p[who]["ground"]
        marks = []
        narr = copy.deepcopy(narr) if narr is not None else narrate.Narrator(g)
        quiet = quiet or {}
        for i in range(1, horizon + 1):
            k = mine.keys(g.p[who])
            ok = mate_keys(other_m, g.p[other])
            ev = g.beat({who: k, other: ok})
            sec = f"{i * 0.2:.1f} 秒"
            p = g.p[who]
            for item in narr.describe(g, ev)[1]:
                if narrate.done_by(item) not in (None, who):
                    continue
                said = narrate.said_by(item, who).rstrip("。")
                if heard is not None:
                    heard.append((said, i))
                if not any(abs(i - j) <= QUIET_BEATS for j in quiet.get(said, ())):
                    marks.append((f"{sec}{said}", True))
            for e in ev:
                if e["type"] == "gem" and e.get("who") == who:
                    marks.append((f"{sec}捡到{eyes.ONE[who]}", True))
                if e["type"] == "spared" and e.get("who") == other and not o_dead:
                    o_dead = f"{sec}时{SEEN[other]}会掉进{e.get('by', '')}"
                if e["type"] == "death" and e.get("who") == who:
                    marks.append(f"{sec}掉进{e.get('by', '')}，死（列 {p['x']:.1f}）")
                    return done(_join(marks))
                if e["type"] == "death":            # 不开“队友不会死”时（对照检查）
                    marks.append(f"{sec}{SEEN[other]}先出事了")
                    return _join(marks)
                if e["type"] == "win":
                    marks.append(f"{sec}过关")
                    return done(_join(marks))
            if other_m is not None:
                other_m.after(g.p[other], g, other)
            end = mine.after(p, g, who)
            if end:
                marks.append(f"{sec}{end[0]}")
                if not end[1] and not isinstance(mine, (mc.Wait, mc.WaitUntil)):
                    for j in range(1, TAIL + 1):       # 做完松手再看一小会儿：只有会死才多说
                        ok = mate_keys(other_m, g.p[other])
                        ev = g.beat({who: set(), other: ok})
                        if other_m is not None:
                            other_m.after(g.p[other], g, other)
                        by = _died(ev, who)
                        if by is not None:
                            marks.append(f"{(i + j) * 0.2:.1f} 秒掉进{by}，死（列 {g.p[who]['x']:.1f}）")
                            break
                return done(_join(marks))
            if not p["ground"]:
                air = True
            elif air:
                air = False
                marks.append(f"{sec}落地 列 {p['x']:.1f} 行 {p['y']:.1f}（{_under(g, who)}）")
        p = g.p[who]
        marks.append(f"{horizon * 0.2:.0f} 秒后还没做完，在 列 {p['x']:.1f} 行 {p['y']:.1f}"
                     f"{'，在空中' if not p['ground'] else ''}")
        return done(_join(marks))
    finally:
        g.spare = ()


def still_news(g, who, other_m, horizon=HORIZON, spare=True, narr=None):
    """站着不动的话，这段时间里也会看到的世界变化（平台本来就在走、她扳了拉杆平台开始动……）：{话: [第几拍…]}。
    手感只说和这个不一样的：做这个动作，世界会多出什么变化。g 跑完不读回，调用的人自己读档。"""
    heard = []
    run_macro(g, who, mc.Wait(None).start(g.p[who]), other_m, spare=spare, horizon=horizon, heard=heard, narr=narr)
    out = {}
    for said, i in heard:
        out.setdefault(said, []).append(i)
    return out


MACRO = 2                 # 试路时一个动作按住 2 拍
REACH_BEATS = 50          # 一段路最多试 10 秒
REACH_NODES = 3000        # 一段路最多试这么多种局面


def reach(g, who, target, budget=REACH_BEATS, max_nodes=REACH_NODES):
    """从 g 的当前局面出发，各种按法组合着试，看能不能站到 target 附近（先试离目标近的，相同局面不重复试）。
    能到：g 停在到达时的局面（下一段接着从这里试），返回 (True, 拍数, None)。
    到不了：g 读回出发时的局面，返回 (False, None, (最近的列, 行, 差几格))。"""
    other = OTHER[who]
    g.spare = {other}
    tx, ty = target
    root = save(g)
    frontier = [(0.0, 0, root, 0)]            # (离目标多远 + 用时, 序号, 局面, 拍数)
    seen = set()
    seq = 0
    p = g.p[who]
    best = (p["x"], p["y"], abs(p["x"] - tx) + abs(p["y"] - ty))
    n = 0
    while frontier and n < max_nodes:
        _, _, snap, depth = heapq.heappop(frontier)
        for _name, keys in OPTIONS:
            n += 1
            load(g, snap)
            dead = False
            for _ in range(MACRO):
                ev = g.beat({who: keys, other: set()})
                if any(e["type"] == "death" and e.get("who") == who for e in ev):
                    dead = True
                    break
            if dead:
                continue
            p = g.p[who]
            key = (round(p["x"] * 2), round(p["y"] * 2), p["ground"], (p["vx"] > 0.5) - (p["vx"] < -0.5),
                   round(p["vy"]))
            if key in seen:
                continue
            seen.add(key)
            d = abs(p["x"] - tx) + abs(p["y"] - ty)
            if d < best[2]:
                best = (p["x"], p["y"], d)
            if p["ground"] and abs(p["x"] - tx) < 1.3 and abs(p["y"] - ty) < 1.0:
                return True, depth + MACRO, None
            if depth + MACRO < budget:
                seq += 1
                heapq.heappush(frontier, (d + 0.15 * (depth + MACRO), seq, save(g), depth + MACRO))
    load(g, root)
    return False, None, best


SKILL_BEATS = 40          # 身体的手艺：最多想好 8 秒的走法
STEP = 2                  # 找路时一个按法按住 2 拍


def moving_sig(g):
    """会动的东西现在在哪（平台走了多远、箱子在哪、滑轮两边的高低），找路去重用。"""
    return (tuple(round(p["disp"] * 2) for p in g.platforms),
            tuple((round(b["body"].position[0] * 2), round(b["body"].position[1] * 2)) for b in g.boxes),
            tuple(round(pl["sides"][0]["body"].position[1] * 2) for pl in g.pulleys))


def plan_many(g, who, goals, other_m=None, budget=SKILL_BEATS, max_nodes=None, stats=None):
    """一次试遍：从当前局面按时间先后把各种按法都试一遍（先试用时短的，相同局面不重复），
    看哪些“去哪儿”能到、最快怎么到。返回 {第几个目标: [(键, 列, 行)…]}，没找到的不在里面。
    身体的手艺就是这次试的范围（max_nodes 种局面、budget 拍以内）。g 最后读回出发时的局面。
    stats（字典）给了就填：n 试了几种按法；all 是不是把能到的局面都试完了（没撞上局面数和拍数的上限）。"""
    max_nodes = max_nodes or SKILL_ALL
    other = OTHER[who]
    g.spare = {other}
    root = save(g)
    lean0 = [lv["lean"] for lv in g.levers]
    own = [{getattr(q, "lever", None)} for q in goals]     # 推拉杆的目标：撞它本身不算“顺路碰了别的”
    nodes = [(None, None)]
    found = {}
    todo = set(range(len(goals)))
    dirty = {}                       # 只有顺路撞倒别的拉杆才到得了的走法（后备）
    for i in list(todo):
        if goals[i].done(g, who):
            found[i] = []
            todo.discard(i)
    frontier = [(0, 0, 0, root, copy.deepcopy(other_m) if other_m is not None else None)]
    seen = set()
    n = 0
    cut = False                      # 有没有因为拍数到顶没再往下试

    def path(i):
        out = []
        while i:
            i, seg = nodes[i]
            out[:0] = seg
        return out

    try:
        while frontier and todo and n < max_nodes:
            _prio, depth, idx, snap, om = heapq.heappop(frontier)
            for _name, keys in OPTIONS:
                n += 1
                load(g, snap)
                o = copy.deepcopy(om) if om is not None else None
                seg = []
                dead = False
                hits, hit_ids = [], set()
                for _ in range(STEP):
                    ok = mate_keys(o, g.p[other])
                    ev = g.beat({who: set(keys), other: ok})
                    if o is not None:
                        o.after(g.p[other], g, other)
                    q = g.p[who]
                    seg.append((set(keys), q["x"], q["y"]))
                    if any(e["type"] == "death" and e.get("who") == who for e in ev):
                        dead = True
                        break
                    for i in todo:
                        if i not in hit_ids and goals[i].done(g, who):
                            hit_ids.add(i)
                            if _safe_after(g, who, o):   # 到了以后松手马上就死的（擦边拿钻滑进池子）不算到
                                hits.append((i, len(seg)))
                if dead:
                    continue
                nodes.append((idx, seg))
                me = len(nodes) - 1
                moved = {j for j, lv in enumerate(g.levers) if lv["lean"] != lean0[j]}
                for i, k in hits:
                    if moved <= own[i]:
                        found[i] = path(idx) + seg[:k]
                        todo.discard(i)
                    elif i not in dirty:             # 顺路撞倒了别的拉杆：先记着，不撞的走法找不到才用它
                        dirty[i] = path(idx) + seg[:k]
                q = g.p[who]
                # 相同局面不重复试。状态粒度保持有限，让整张可达图能在 WHOLE_ALL 配额内收敛。
                key = (round(q["x"] * 2), round(q["y"] * 2), q["ground"],
                       (q["vx"] > 0.5) - (q["vx"] < -0.5),
                       round(q["vy"]), moving_sig(g),
                       tuple(lv["lean"] for lv in g.levers))
                if key in seen:
                    continue
                seen.add(key)
                if depth + STEP < budget:
                    heapq.heappush(frontier, (depth + STEP + LEVER_COST * len(moved), depth + STEP, me, save(g), o))
                else:
                    cut = True
        if stats is not None:
            stats.update(n=n, all=not todo or (not frontier and not cut))
        for i in todo:
            if i in dirty:
                found[i] = dirty[i]
        return found
    finally:
        load(g, root)
        g.spare = ()


LEVER_COST = 10           # 找路时顺路撞倒了拉杆的走法往后排 2 秒：不撞的走法慢 2 秒以内都先用它
SKILL_ALL = 3000          # 一次试遍最多试这么多种局面（约 2 秒墙上时间，够得着 4–5 秒路程；再远的要脑子拆成几段）
WHOLE_BEATS = 200         # 给脑子的“走法试完了没有”：最多 40 秒路程
WHOLE_ALL = 14000         # 最多试这么多种局面（约 10 秒墙上时间）；冒险 4 一格格隔开，每处 1.3 万种以内就试完了


def reach_all(g, who, other_m=None):
    """从 g 的当前局面出发，who 不管走多远（WHOLE_BEATS 拍、WHOLE_ALL 种局面以内）到得了哪些“去哪儿”。
    队友照 other_m 做完、然后站着（None = 一直站着）；机关只照 who 自己碰的变。g 最后读回出发时的局面。
    返回 (到得了的名字, 到不了的名字, 试完了没有)。没试完时“到不了的”只是没找到，不算数。"""
    gs = mc.goals(g, who)
    st = {}
    found = plan_many(g, who, gs, other_m, budget=WHOLE_BEATS, max_nodes=WHOLE_ALL, stats=st)
    return ([q.name for i, q in enumerate(gs) if i in found], [q.name for i, q in enumerate(gs) if i not in found],
            st["all"])


class Seer:
    """跟着真局面走的影子。每条命开头 reset()，每拍 follow(keys)。"""

    def __init__(self, level):
        self.level = level
        self.reset()

    def reset(self):
        self.plans = {}           # 找路结果：局面一模一样时（比如两人都站着）直接沿用
        self.wholes = {}          # “到得了哪儿”：大的局面一样就沿用（_coarse_key）
        self.life = []
        self.g = fork(self.level, [])

    def follow(self, keys):
        self.life.append({w: set(keys[w]) for w in kernel.WHO})
        self.g.beat(keys)

    def _align(self, real):
        a, b = self.g, real
        d = max(abs(a.p[w]["x"] - b.p[w]["x"]) + abs(a.p[w]["y"] - b.p[w]["y"]) +
                0.1 * (abs(a.p[w]["vx"] - b.p[w]["vx"]) + abs(a.p[w]["vy"] - b.p[w]["vy"])) +
                (a.p[w]["ground"] != b.p[w]["ground"]) +
                (a.chars[w]["jump_held"] != b.chars[w]["jump_held"])
                for w in kernel.WHO)
        b1 = [bx["body"] for bx in a.boxes] + [s["body"] for pl in a.pulleys for s in pl["sides"]]
        b2 = [bx["body"] for bx in b.boxes] + [s["body"] for pl in b.pulleys for s in pl["sides"]]
        d += sum(abs(p.position[0] - q.position[0]) + abs(p.position[1] - q.position[1]) for p, q in zip(b1, b2))
        if d > DRIFT:
            self.g = fork(self.level, self.life)

    def menu(self, real, who, now_keys, now_jl, other_keys, other_jl=False):
        """按键级的菜单（旧的，游戏里已经不用，只剩 tools/check_foresight.py 拿它核对按键级手感）：
        所有按法 + 各自的结果。返回 [(名字, 按键, 落地就跳?, 结果, 是不是现在这样)]。
        队友照她现在这样接着动。不算队友自己会怎样（真人看不到队友的将来）。"""
        self._align(real)
        g = self.g
        snap = save(g)
        g.dry = True
        out = []
        try:
            opts = [(f"按住 {n}", k, False) for n, k in OPTIONS]
            if not g.p[who]["ground"]:          # 在空中：多两种“一落地就跳”
                opts[2:2] = [("按住 →，一落地就按 ↑", {"R"}, True), ("按住 ←，一落地就按 ↑", {"L"}, True)]
            for name, keys, jl in opts:
                load(g, snap)
                now = keys == set(now_keys) and jl == bool(now_jl)
                out.append((name, keys, jl, _try(g, who, keys, set(other_keys), jl, other_jl), now))
        finally:
            load(g, snap)
            g.dry = False
        return out

    def macro_menu(self, real, who, cur, other_m, narr=None):
        """菜单：这一刻能做的动作 + 各自做下去会怎样。返回 ([(名字, 动作, 手感)], [想不出走法的“去哪儿”动作])。
        “去哪儿”先让身体找好走法（找不到的不进菜单，单列出来）。
        队友照她现在这个动作接着做（做完就站着）。不算队友自己会怎样：真人看不到队友的将来。"""
        self._align(real)
        g = self.g
        snap = save(g)
        g.dry = True
        out, cant = [], []
        try:
            items = mc.menu(g, who, cur)
            gos = [m for _, m in items if isinstance(m, mc.GoTo) and m is not cur]
            key = self._state_key(g, who, other_m)
            names = tuple(m.name for m in gos)
            if (key, names) not in self.plans:
                st = {}
                found = plan_many(g, who, [m.goal for m in gos], other_m, stats=st) if gos else {}
                if len(self.plans) > 200:
                    self.plans.clear()
                self.plans[(key, names)] = found
            found = self.plans[(key, names)]
            for i, m in enumerate(gos):
                m.set_plan(found.get(i))

            def horizon(m):
                return max(HORIZON, len(m.plan) - m.i + 1) if isinstance(m, mc.GoTo) else HORIZON
            load(g, snap)
            quiet = still_news(g, who, other_m, max([HORIZON] + [horizon(m) for _, m in items
                                                                 if not (isinstance(m, mc.GoTo) and m.plan is None)]),
                               narr=narr)
            for name, m in items:
                if isinstance(m, mc.GoTo) and m.plan is None:
                    cant.append(m)
                    continue
                load(g, snap)
                out.append((name, m, run_macro(g, who, m, other_m, horizon=horizon(m), quiet=quiet, narr=narr)))
        finally:
            load(g, snap)
            g.dry = False
        return out, cant

    @staticmethod
    def _state_key(g, who, other_m):
        """找路要看的全部：两个人的位置速度、机关、队友正在做的动作。一模一样才沿用。"""
        ps = tuple((round(g.p[w]["x"], 2), round(g.p[w]["y"], 2), round(g.p[w]["vx"], 1), round(g.p[w]["vy"], 1),
                    g.p[w]["ground"], g.chars[w]["jump_held"]) for w in kernel.WHO)
        gad = (tuple(lv["lean"] for lv in g.levers), tuple(bt["down"] for bt in g.buttons),
               tuple(round(p["disp"], 2) for p in g.platforms),
               tuple((round(b["body"].position[0], 2), round(b["body"].position[1], 2)) for b in g.boxes),
               tuple((round(s["body"].position[0], 2), round(s["body"].position[1], 2),
                      round(s["body"].linearVelocity[1], 1)) for pl in g.pulleys for s in pl["sides"]),
               len(g.gem_fix))
        om = ((other_m.name, other_m.i, other_m.done, getattr(other_m, "fixes", 0)) if other_m is not None else None)
        return who, ps, gad, om

    def stand(self, real, who, other_m):
        """从现在起站着不动 3 秒的手感。脚下空了（平台沉了、走了）也接着看下去。"""
        self._align(real)
        g = self.g
        snap = save(g)
        g.dry = True
        try:
            m = mc.Wait(None).start(g.p[who])
            m.surprise_on_fall = False
            return run_macro(g, who, m, other_m)
        finally:
            load(g, snap)
            g.dry = False

    def whole(self, real, who, other_m):
        """身体把从这里出发的走法全试一遍（WHOLE_BEATS 拍、WHOLE_ALL 种局面以内），给脑子看。
        试完了返回 (到得了的, 到不了的)（“去哪儿”的名字）；没试完（地方太开阔）返回 None，不下结论。
        队友照她现在这个动作做完、然后站着；机关只照这边自己碰的变。局面一模一样时沿用。"""
        self._align(real)
        g = self.g
        key = self._coarse_key(g, who, other_m)
        if key not in self.wholes:
            snap = save(g)
            g.dry = True
            try:
                can, cant, done = reach_all(g, who, other_m)
                if len(self.wholes) > 500:
                    self.wholes.clear()
                self.wholes[key] = (can, cant) if done else None
            finally:
                load(g, snap)
                g.dry = False
        return self.wholes[key]

    @staticmethod
    def _coarse_key(g, who, other_m):
        """“到得了哪儿”只看大的：两个人在哪一格、站着没有，机关什么样（平台、箱子、滑轮按格算），队友在做哪个动作。
        这些一样，到得了的地方就一样，沿用上次试的。"""
        ps = tuple((round(g.p[w]["x"]), round(g.p[w]["y"]), g.p[w]["ground"]) for w in kernel.WHO)
        gad = (tuple(lv["lean"] for lv in g.levers), tuple(bt["down"] for bt in g.buttons),
               tuple(round(p["disp"]) for p in g.platforms),
               tuple((round(b["body"].position[0]), round(b["body"].position[1])) for b in g.boxes),
               tuple(round(s["body"].position[1]) for pl in g.pulleys for s in pl["sides"]),
               len(g.gem_fix))
        return who, ps, gad, other_m.name if other_m is not None else None

    def replan(self, real, who, goal, other_m):
        """走岔了：从现在这里重新找一条去同一个地方的走法（像人被撞了一下、顺手调整），找不到返回 None。"""
        self._align(real)
        g = self.g
        snap = save(g)
        g.dry = True
        try:
            return plan_many(g, who, [goal], other_m).get(0)
        finally:
            load(g, snap)
            g.dry = False

    def check_route(self, real, who, route, max_legs=6):
        """试一段路：脑子定的一串落脚点，照真物理一段段试能不能走到（队友按站着不动算）。
        只说能不能到、要多久、到不了时最近能到哪，不说怎么按。返回 [(第几个点, 文字)]。"""
        self._align(real)
        g = self.g
        root = save(g)
        g.dry = True
        out = []
        try:
            for i, (tx, ty) in enumerate(route[:max_legs], 1):
                ok, beats, best = reach(g, who, (tx, ty))
                if ok:
                    out.append((i, f"第 {i} 个落脚点 列 {tx:g} 行 {ty:g}：能到（约 {beats * 0.2:.1f} 秒）"))
                    continue
                bx, by, bd = best
                out.append((i, f"第 {i} 个落脚点 列 {tx:g} 行 {ty:g}：从上一个点出发，10 秒内试了各种走法都到不了，"
                               f"最近只能到 列 {bx:.0f} 行 {by:.0f}（还差 {bd:.0f} 格）"))
                break
        finally:
            load(g, root)
            g.dry = False
            g.spare = ()
        return out
