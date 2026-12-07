"""想一想：脑子在影子局面里把事情过一遍，下个念头告诉她结果。两种：
  一句“要是……”（setup / answer）：摆出那个样子，两个人各自不管走多远到得了哪儿试一遍。
  一串动作（rehearse）：{"我": [步子…], "她": [步子…]}，从现在起两个人同时照着做，身体和真的是同一套
     （macro.py 的动作、找路、走岔了重找 mc.advance、暂时去不了原地等），说每一步怎样、在哪儿死了或卡住、跑完各在哪儿。
     这就是“把整关在脑子里过一遍，在脑子里死了就重来”：推什么、怎么排由她定，推通了她自己记成计划，
     真身体还是只做她每个念头点的步子（不加执行层）。
问什么由她定，答回去的只是事实，不替她想该怎么走、谁先谁后。
起因：冒险 4 的两局（160503、124717）三分之一的念头里，打算写的就是“要是她扳 (25,15) 向右，台子就滑过来，我就能上去”
——她们一直在用嘴推演，推错了也照着做（160503 火在坑底等了两百多拍，等的就是一条推错的“要是”：她以为大肥鱼够得着那根杆）。
2026-11-27 那局（两边 Haiku）35 句“要是”里 25 句写的是一串（“拉杆倒向左，平台往右动，我站上去就能上去一层”），只答一个样子接不住。

“要是”里能写的（一句里用；、，分开，没写的照现在的样子）：
  拉杆倒向哪边：拉杆甲倒向右 / 拉杆（列 25 行 15）倒向右 / (25,15) 往右
  谁站在哪儿：我站在 行 15 列 24–26 / 她在按钮（列 10 行 14）上 / 她在拉杆乙旁边 / 我在红门 /
             我在平台A上 / 我在会动的平台（列 16–19 行 13）上 / 她在吊在滑轮上的平台（列 33–36 行 6）上
摆法：拉杆照写的倒过去，它管的平台直接摆到头（“平台走到头以后”）；人摆到那儿、松手站一会儿（站不住、会出事的照实说）。
算一个人时另一个站着不动（站在按钮上就一直压着）。看不懂的照实说没看懂。
"""
import copy
import json
import re

import eyes
import foresee
import kernel
import macro as mc
import narrate
from common import FIX_MAX, NAME, OTHER, RETRY_BEATS, SEEN

MAX_Q = 2                 # 一个念头最多想几个“要是”
SETTLE = 3                # 人摆上去以后松手站几拍（落稳）
SEQ_STEPS = 10            # 一串动作每人最多几步
SEQ_BEATS = 300           # 一串动作最多推 60 秒
SEQ_STALL = 60            # 12 秒谁都没进展（都在等）就算卡住
SEQ_LINES = 45            # 推演经过最多写这么多行（太长省掉中间）
NUM = r"(\d+(?:\.\d+)?)"
PAIR = re.compile(r"[（(]\s*" + NUM + r"\s*[,，]\s*" + NUM + r"\s*[)）]")
COLROW = re.compile(r"列\s*" + NUM + r"(?:\s*[–\-—~到至]\s*" + NUM + r")?\s*行\s*" + NUM)
ROWCOL = re.compile(r"行\s*" + NUM + r"\s*列\s*" + NUM + r"(?:\s*[–\-—~到至]\s*" + NUM + r")?")


def questions(v):
    """回话里的 imagine → 最多 MAX_Q 个：一串动作（字典，值是步子列表）原样留着；别的变成一句“要是”。"""
    if not v:
        return []
    if isinstance(v, (str, dict)):
        v = [v]
    out = []
    for q in v if isinstance(v, list) else []:
        if isinstance(q, dict) and any(isinstance(x, list) for x in q.values()):
            out.append({str(k): [str(s)[:80] for s in x][:SEQ_STEPS] for k, x in q.items() if isinstance(x, list)})
            continue
        if isinstance(q, dict):
            q = "；".join(f"{k} {x}" if not isinstance(x, dict) else
                         "；".join(f"{k} {kk} {vv}" for kk, vv in x.items()) for k, x in q.items())
        q = str(q).strip()
        if q:
            out.append(q[:200])
    return out[:MAX_Q]


def text_of(q):
    """记录、打印用：一串动作写成一行。"""
    return q if isinstance(q, str) else json.dumps(q, ensure_ascii=False)


def _spot(text):
    """一句里写的位置：(列, 行) 或 (列起, 列止, 行)。东西的坐标写成“列 x 行 y”，地写成“行 r 列 a–b”。"""
    m = ROWCOL.search(text)
    if m:
        r, a, b = float(m.group(1)), float(m.group(2)), float(m.group(3) or m.group(2))
        return min(a, b), max(a, b), r
    m = COLROW.search(text)
    if m:
        a, b, r = float(m.group(1)), float(m.group(2) or m.group(1)), float(m.group(3))
        return min(a, b), max(a, b), r
    return None


def _near(items, sp, key):
    """离写的坐标最近的那个（没写坐标、只有一个时就是它）。"""
    if not items:
        return None
    if sp is None:
        return items[0] if len(items) == 1 else None
    cx, r = (sp[0] + sp[1]) / 2, sp[2]
    best = min(items, key=lambda it: abs(key(it)[0] - cx) + abs(key(it)[1] - r))
    x, y = key(best)
    return best if abs(x - cx) <= max(2.5, (sp[1] - sp[0]) / 2 + 1.5) and abs(y - r) <= 2.5 else None


def _named_gadget_index(g, kind, s):
    """从稳定名字中认出机关；坐标仍可用作旧写法和交叉核对。"""
    prefix, names = ("拉杆", eyes.gadget_names(g)[0]) if kind == "lever" else ("平台", eyes.gadget_names(g)[1])
    return next((i for i, name in enumerate(names)
                 if re.search(re.escape(prefix) + r"\s*" + re.escape(name), s)), None)


def _where(g, w, me, s):
    """话里说的是哪个东西 / 哪块地：返回 (种类, 那个东西) 或 (None, 为什么认不出)。
    一句“要是”里摆人（_place）和一串动作里的“去哪儿”（_goal）都靠它认。w：要去 / 要摆的那个人；me：在想的人。
    有坐标就找离坐标最近的那个；没写坐标、这种东西只有一个时就是它。"""
    sp = _spot(s)
    if "按钮" in s:
        bt = _near(g.buttons, sp, lambda b: (b["x"], b["y"]))
        return ("button", bt) if bt else (None, "找不到那个按钮")
    if "杆" in s:
        i = _named_gadget_index(g, "lever", s)
        lv = g.levers[i] if i is not None else _near(g.levers, sp, lambda v: (v["x"], v["y"]))
        return ("lever", lv) if lv else (None, "找不到那根拉杆")
    if "门" in s:                       # 红 / 蓝 写明了就是它；“她的”是对方的；“我的”是自己的；不说就是要去的那个人自己的
        return "door", ("fire" if "红" in s else "water" if "蓝" in s else OTHER[me] if re.search("她的|对方", s)
                        else me if re.search("我的|自己", s) else w)
    if "书" in s or "饭团" in s:
        owner = "fire" if "书" in s else "water"
        pos = _near([tuple(f.userData["pos"]) for f in g.gem_fix if f.userData["gem"] == owner], sp, lambda q: q)
        return ("gem", (owner, pos)) if pos else (None, "那儿没有（或者已经捡了）")
    if "吊" in s or "滑轮" in s:
        ij = _near([(i, j) for i, pl in enumerate(g.pulleys) for j in range(2)], sp,
                   lambda q: tuple(g.pulleys[q[0]]["sides"][q[1]]["body"].position))
        return ("hang", ij) if ij else (None, "找不到那块吊着的平台")
    if "平台" in s:
        i = _named_gadget_index(g, "platform", s)
        if i is None:
            i = _near(list(range(len(g.platforms))), sp, lambda k: tuple(g.platforms[k]["body"].position))
        return ("plat", i) if i is not None else (None, "找不到那块平台")
    if "箱" in s:
        i = _near(list(range(len(g.boxes))), sp, lambda k: tuple(g.boxes[k]["body"].position))
        return ("box", i) if i is not None else (None, "找不到那个箱子")
    if "身边" in s:
        return "mate", None
    if sp:                              # 一块地：认成地图上那一行和写的列重叠的那块；对不上就照写的位置
        a, b, r = sp
        for fr, fa, fb in mc.floors(g):
            if fr == round(r) and fa - 0.5 <= b and a <= fb + 0.5:
                return "floor", (fr, fa, fb, a, b)
        return "spot", (a, b, r)
    return None, "没认出是哪儿"


def _place(g, who, me, clause):
    """这句里说的人该摆到哪儿：返回 ((x, y), 怎么说的) 或 (None, 为什么摆不了)。"""
    kind, x = _where(g, who, me, clause)
    if kind is None:
        return None, x
    if kind == "button":
        return (x["x"], x["y"] - 0.3), f"按钮（列 {x['x']:g} 行 {x['y']:g}）上"
    if kind == "lever":
        i = next(i for i, lv in enumerate(g.levers) if lv is x)
        return (x["x"], x["y"] - 0.3), f"{eyes.lever_label(g, i)}旁边"
    if kind == "door":
        d = g.doors[x]
        return (d["x"], d["y"] + 0.2), f"{'红' if x == 'fire' else '蓝'}门"
    if kind == "gem":
        owner, (gx, gy) = x
        return (gx, gy), f"{eyes.ITEM[owner]}（列 {gx:g} 行 {gy:g}）那儿"
    if kind == "hang":
        px, py = g.pulleys[x[0]]["sides"][x[1]]["body"].position
        return (px, py - 0.9), "吊在滑轮上的平台上"
    if kind == "plat":
        p = g.platforms[x]
        px, py = p["body"].position
        return (px, py - 0.9), f"{eyes.plat_label(g, x, now=True)}上"
    if kind == "box":
        bx = g.boxes[x]
        px, py = bx["body"].position
        return (px, py - bx["half"] - 0.8), "箱子上"
    if kind == "mate":
        q = g.p[OTHER[who]]
        return (q["x"] + 1, q["y"]), f"{SEEN[OTHER[who]]}身边"
    if kind == "floor":
        fr, fa, fb, a, b = x
        return (min(max((a + b) / 2, fa), fb), fr - 0.3), f"行 {fr} 列 {a:g}" + (f"–{b:g}" if b != a else "")
    a, b, r = x
    return ((a + b) / 2, r - 0.3), f"行 {r:g} 列 {a:g}" + (f"–{b:g}" if b != a else "")


def _who_in(clause, me):
    o = OTHER[me]
    if re.search(r"她|对方|" + SEEN[o], clause):
        return o
    if re.search(r"我|自己", clause):
        return me
    return None


def _settle_platform(lv):
    """拉杆倒过去了：它管的平台直接摆到头。"""
    p = lv.get("platform")
    if p is None:
        return
    p["on"] = lv["lean"] == lv["on_lean"]
    tgt = p["travel"] if p["on"] else 0.0
    hx, hy = p["home"]
    p["body"].transform = ((hx + p["axis"][0] * tgt, hy + p["axis"][1] * tgt), p["body"].angle)
    p["body"].linearVelocity = (0, 0)
    p["disp"] = tgt


def _put(g, w, pos):
    b = g.chars[w]["body"]
    b.transform = (pos, 0)
    b.linearVelocity = (0, 0)
    b.awake = True
    g.chars[w]["ground"] = False


def _settle(g):
    """摆好以后松手站几拍。返回 {谁: 掉进了什么}（试跑里不真死）。"""
    g.spare = set(kernel.WHO)
    hurt = {}
    try:
        for _ in range(SETTLE):
            for e in g.beat({}):
                if e["type"] == "spared":
                    hurt[e["who"]] = e.get("by", "")
    finally:
        g.spare = ()
    return hurt


def setup(g, me, text):
    """照这句“要是”把影子摆好。返回 (摆成了什么样的说明列表, 没看懂/摆不上的列表)。g 由调用的人存档读档。"""
    s = PAIR.sub(lambda m: f"（列 {m.group(1)} 行 {m.group(2)}）", str(text))
    clauses = [c.strip() for c in re.split(r"[；;。\n，,、]|->|→|——", s) if c.strip()]
    did, bad = [], []
    flipped, places = [], {}
    last_lever = None                           # 前一句提到的拉杆（“她站在拉杆（列 25 行 15）旁边，杆往右”）
    for c in clauses:
        c0 = re.sub(r"^(要是|如果|假如|假设|那样|然后|并且|而且|同时)", "", c)
        w = _who_in(c0, me)
        sp = _spot(c0)
        named_lv = _named_gadget_index(g, "lever", c0)
        lv_here = g.levers[named_lv] if named_lv is not None else (
            _near(g.levers, sp, lambda v: (v["x"], v["y"])) if sp else None)
        lever_said = "杆" in c0 or lv_here is not None
        if lever_said and re.search(r"[左右]", c0) and not re.search(r"站|待|蹲|旁边", c0):
            lv = lv_here or (last_lever if sp is None and len(g.levers) > 1 else _near(g.levers, sp, lambda v: (v["x"], v["y"])))
            if lv is None:
                bad.append(f"「{c}」：找不到那根拉杆")
                continue
            last_lever = lv
            side = re.findall(r"[左右]", c0)[-1]
            lv["lean"] = 1 if side == "右" else -1
            flipped.append(lv)
            i = next(i for i, item in enumerate(g.levers) if item is lv)
            did.append(f"{eyes.lever_label(g, i)}倒向{side}")
            continue
        if lv_here is not None:
            last_lever = lv_here
        if w is None:
            if c0 and not re.fullmatch(r"(会怎样|会怎么样|怎么样|呢|吗|的话)[？?]*", c0):
                bad.append(f"「{c}」：没看懂")
            continue
        pos, how = _place(g, w, me, c0)
        if pos is None:
            bad.append(f"「{c}」：{how}")
            continue
        places[w] = (pos, how)
    for lv in flipped:
        _settle_platform(lv)
    for w, (pos, how) in places.items():
        _put(g, w, pos)
    hurt = _settle(g)
    for w in kernel.WHO:
        p = g.p[w]
        name = "你" if w == me else SEEN[w]
        if w in places:
            (x, y), how = places[w]
            if w in hurt:
                bad.append(f"{name}站到{how}：会掉进{hurt[w]}")
            elif not p["ground"] or abs(p["x"] - x) + abs(p["y"] - y) > 1.5:
                did.append(f"{name}站到{how}（站不住，落到了 列 {p['x']:.1f} 行 {p['y']:.1f}）")
            else:
                did.append(f"{name}站到{how}（列 {p['x']:.1f} 行 {p['y']:.1f}）")
        else:
            did.append(f"{name}在原地（列 {p['x']:.1f} 行 {p['y']:.1f}）")
    return did, bad, hurt, bool(flipped or places)


def nm(name, me, mine):
    """“去哪儿”的名字缩短；她那份换成从你这边说（她的门、你身边）。"""
    s = re.sub(r"^去 行 (\d+) 列 ([\d–]+) 那块地$", r"行\1 列\2", name)
    s = re.sub(r"^(去拿|站到|去)", "", s).replace("旁边", "").replace("上（现在在", "（现在在")
    if not mine:
        s = s.replace("你的门", "她的门").replace(f"{SEEN[me]}身边", "你身边")
    return s


def listing(names, me, mine):
    things = [nm(n, me, mine) for n in names if "那块地" not in n]
    floors = [nm(n, me, mine) for n in names if "那块地" in n]
    if floors:
        things.append("地：" + "、".join(floors))
    return "；".join(things) or "（哪儿都去不了）"


def _reach_lines(g, me, skip=()):
    """两个人各自从 g 这会儿出发，不管走多远到得了哪儿（另一个站着不动）。"""
    out = []
    for w in (me, OTHER[me]):
        if w in skip:
            continue
        can, _cant, done = foresee.reach_all(g, w)
        out.append(f"  {'你' if w == me else SEEN[w]}不管走多远到得了：{listing(can, me, w == me)}"
                   + ("（试完了，别的都到不了）" if done else "（没试完：只说找到的，可能还有）"))
    return out


def answer(seer, real, me, q, curs=None):
    """在影子局面里想一想：一句“要是”（摆出那个样子）或一串动作（照着做一遍）。返回给脑子看的一段话。
    curs：两个人真身体手上正在做的动作（一串动作里没写步子的那个照它做完、然后站着）。影子最后读回原样。"""
    seer._align(real)
    g = seer.g
    snap = foresee.save(g)
    g.dry = True
    try:
        if isinstance(q, dict):
            return _rehearse(g, me, q, curs or {})
        did, bad, hurt, changed = setup(g, me, q)
        if not changed and bad:                 # 一处都没摆成：不算，照实说没看懂（什么都不改的“要是”照样算：现在谁到得了哪儿）
            return f"你想：{q}\n没看懂你想的是什么样子：" + "；".join(bad)
        lines = [f"你想：{q}", "照这样摆的：" + "；".join(did)
                 + "（倒过去的拉杆管的平台已经走到头；算一个人时另一个站着不动）"]
        lines += [f"  {'你' if w == me else SEEN[w]}：摆到那儿就会掉进{hurt[w]}" for w in (me, OTHER[me]) if w in hurt]
        lines += _reach_lines(g, me, skip=hurt)
        if bad:
            lines.append("  （没照着摆的：" + "；".join(bad) + "）")
        return "\n".join(lines)
    finally:
        foresee.load(g, snap)
        g.dry = False
        g.spare = ()


# ---------------- 一串动作 ----------------
SIDE = {"左": "L", "右": "R"}


def _who_key(k, me):
    """步子列表是谁的：“我/你/自己/自己的名字”是她自己，“她/对方/对方的名字”是另一个。"""
    o = OTHER[me]
    if re.search("她|对方|" + SEEN[o] + "|" + NAME[o], k):
        return o
    if re.search("我|你|自己|" + SEEN[me] + "|" + NAME[me], k):
        return me
    return None


def _goal(g, w, me, s):
    """一串动作里的“去哪儿” → (Goal, "") 或 (None, 为什么认不出)。和菜单里的“去哪儿”是同一批目标（macro.py）。"""
    kind, x = _where(g, w, me, s)
    if kind is None:
        return None, x
    if kind == "button":
        return mc.Spot(f"站到按钮（列 {x['x']:g} 行 {x['y']:g}）上", x["x"], x["y"] - 0.3, 0.6, 0.8), ""
    if kind == "lever":
        return None, "菜单里没有“去拉杆旁边”了：写“把拉杆（列 x 行 y）推向左/右”"
    if kind == "door":
        d = g.doors[x]
        return mc.Spot(f"去{'红' if x == 'fire' else '蓝'}门", d["x"], d["y"] + 0.2, 0.6, 0.8), ""
    if kind == "gem":
        owner, pos = x
        if owner != w:
            return None, f"{eyes.ITEM[owner]}是{SEEN[owner]}的，她才拿得到"
        return mc.Gem(w, pos), ""
    if kind == "hang":
        return mc.Hang(x[0], x[1], g), ""
    if kind == "plat":
        return mc.Plat(x, g), ""
    if kind == "box":
        return mc.Box(x, g), ""
    if kind == "mate":
        return mc.Mate(w), ""
    if kind == "floor":
        return mc.Floor(*x[:3]), ""
    a, b, r = x
    return mc.Spot(f"去 行 {r:g} 列 {a:g}", (a + b) / 2, r - 0.3, max(1.0, (b - a) / 2 + 0.5), 0.6), ""


def _step(g, w, me, text):
    """一步的文字 → (动作, "") 或 (None, 为什么认不出)。和【试一下】里的动作是同一批（macro.py）。"""
    s = PAIR.sub(lambda m: f"（列 {m.group(1)} 行 {m.group(2)}）", text).strip()
    if "守候" in s or s.startswith("原地等"):          # 菜单里的守候：和真身体一样，平台停稳、她挪了位置就醒（推演里没人说话）
        m = re.search(NUM + r"\s*秒", s)
        kind = ("speak" if "说话" in s and "平台" not in s else "platform" if s.startswith("原地等平台")
                else "mate_move" if s.startswith("原地等队友") else "any")
        return mc.WaitUntil(kind, max(1, round(float(m.group(1)) / 0.2)) if m else 40), ""
    m = re.search(r"等\s*" + NUM + r"\s*秒", s)
    if m:
        return mc.Wait(max(1, round(float(m.group(1)) / 0.2))), ""
    if re.fullmatch(r"(站着不动|站着|不动)", s):
        return mc.Wait(None), ""
    if re.search(r"(扳|推|拨|拉(?!杆))(一下)?.{0,12}杆|杆.{0,12}(扳|推|拨|倒)", s) and not re.search(r"站到|旁边", s):
        side = re.search(r"(?:向|往|到|倒向)([左右])", s)
        if not side:
            return None, "没说推向哪边（写“把拉杆（列 x 行 y）推向左/右”）"
        kind, x = _where(g, w, me, s)
        if kind != "lever":
            return None, "没认出是哪根拉杆（写上它的坐标）"
        return mc.GoTo(mc.Lever(g.levers.index(x), g, 1 if side.group(1) == "右" else -1)), ""
    m = re.search(r"往([左右])走到列\s*" + NUM, s)
    if m:
        return mc.Walk(SIDE[m.group(1)], float(m.group(2))), ""
    m = re.search(r"空中(按([左右])|松手)", s)
    if m:
        return mc.Air(SIDE[m.group(2)] if m.group(2) else None), ""
    m = re.search(r"往([左右])(起)?跳", s)
    if m:
        return mc.Jump(SIDE[m.group(1)], 2 if "松手" in s else None), ""
    if re.search(r"原地(起)?跳|^起跳$|^跳$", s):
        return mc.Jump(None), ""
    m = re.search(r"往([左右])(一直)?走", s)
    if m and not re.search(r"去|站到", s):
        return mc.Walk(SIDE[m.group(1)]), ""
    if re.search(r"^停(住|下)", s):
        return mc.Stop(), ""
    goal, why = _goal(g, w, me, s)
    return (mc.GoTo(goal), "") if goal else (None, why)


def _rehearse(g, me, q, curs):
    """一串动作：从 g 这会儿起，两个人同时照各自的步子做（没写的那个照她手上的动作做完、然后站着），
    身体和真的是同一套：动作 keys()/after()、“去哪儿”找路（foresee.plan_many，和真身体一样的手艺范围）、
    走岔了重找、暂时去不了原地等（mc.advance）、出了意外手指照原样再按 1 拍。
    和真身体不同的只有：点的步子做下去会死也照做（这就是在脑子里死一回）。g 由调用的人存档读档。"""
    o = OTHER[me]
    tag = {me: "你", o: SEEN[o]}
    seq, bad = {}, []
    for k, steps in q.items():
        w = _who_key(k, me)
        if w is None:
            bad.append(f"「{k}」：不知道是谁的步子（写“我”或“她”）")
            continue
        seq[w] = []
        for n, text in enumerate(steps, 1):
            m, why = _step(g, w, me, text)
            if m is None:
                bad.append(f"{tag[w]}第 {n} 步「{text}」：{why}")
            else:
                seq[w].append((n, m))
    head = "你推演：" + "；".join(f"{tag[_who_key(k, me)] if _who_key(k, me) else k}：" + " → ".join(
        f"{n}.{t}" for n, t in enumerate(v, 1)) for k, v in q.items())
    if not any(seq.values()):
        return head + "\n没认出能做的步子：" + "；".join(bad)
    cur = {w: mc.idle(g.p[w]) if w in seq else
           (copy.deepcopy(curs[w]) if curs.get(w) is not None else mc.idle(g.p[w])) for w in kernel.WHO}
    num = {w: 0 for w in kernel.WHO}
    react = {w: 0 for w in kernel.WHO}
    narr = narrate.Narrator(g)
    t0, lines, failed = g.t, [], set()
    end_note = None

    def sec():
        return f"{(g.t - t0) * 0.2:4.1f} 秒"

    def who_step(w):
        return f"{tag[w]}第 {num[w]} 步" if num[w] else f"{tag[w]}手上原来的"

    def replanner(w):
        def replan(goal):                   # 局面（按格算）没变就不再白找一遍：想不出的地方照样想不出
            key = (w, goal.name, foresee.Seer._coarse_key(g, w, None))
            if key in failed:
                return None
            plan = foresee.plan_many(g, w, [goal], cur[OTHER[w]]).get(0)
            if plan is None:
                failed.add(key)
            return plan
        return replan

    still = 0
    for _ in range(SEQ_BEATS):
        for w in kernel.WHO:                    # 手上的做完了：拿下一步
            c = cur[w]
            if react[w] > 0:
                react[w] -= 1
                continue
            if c.done is None:
                continue
            if not seq.get(w):                  # 没有排着的了：站着不动（做完的动作手指别一直按着）
                if c.keys(g.p[w]):
                    cur[w] = mc.idle(g.p[w])
                continue
            if not g.p[w]["ground"]:            # 在半空：松手落地，落了地再做下一步
                if not isinstance(c, mc.Air):
                    cur[w] = mc.Air(None).start(g.p[w])
                continue
            n, m = seq[w].pop(0)
            num[w] = n
            m.start(g.p[w])
            cur[w] = m
            if isinstance(m, mc.GoTo):
                if m.goal.done(g, w):
                    m.done = ("已经在那儿了", False)
                    lines.append(f"{sec()} {who_step(w)}「{m.name}」：已经在那儿了")
                    continue
                plan = replanner(w)(m.goal)
                if plan is None:
                    m.wait_for()
                    lines.append(f"{sec()} {who_step(w)}「{m.name}」：身体想不出走法，原地等着，能去了马上去")
                else:
                    m.set_plan(plan)
        keys = {w: cur[w].keys(g.p[w]) for w in kernel.WHO}
        ev = g.beat(keys)
        for item in narr.describe(g, ev)[1]:
            lines.append(f"{sec()} · {narrate.said_by(item, me).rstrip('。')}")
        for e in ev:
            if e["type"] == "gem":
                lines.append(f"{sec()} · {tag[e['who']]}捡到{'书' if e['who'] == 'fire' else '饭团'}")
            elif e["type"] == "death":
                w = e["who"]
                end_note = (f"第 {(g.t - t0) * 0.2:.1f} 秒{tag[w]}掉进{e.get('by', '')}，死了"
                            f"（{who_step(w)}「{cur[w].name}」，在 列 {g.p[w]['x']:.0f} 行 {g.p[w]['y']:.0f}）")
            elif e["type"] == "win":
                end_note = f"第 {(g.t - t0) * 0.2:.1f} 秒两个人都进了门，过关"
        if end_note:
            break
        progressed = False
        for w in kernel.WHO:                    # 这一拍跑完，身体看一眼手上的（和真身体同一段）
            c = cur[w]
            if c.done is not None:
                continue
            end, _refit, note = mc.advance(c, g.p[w], g, w, replanner(w), g.t, RETRY_BEATS, FIX_MAX)
            if note:
                lines.append(f"{sec()} {who_step(w)}：{note}")
            if end:
                lines.append(f"{sec()} {who_step(w)}「{c.name}」：{end[0]}")
                react[w] = foresee.REACT if end[1] else 0
                progressed = True
        busy = any(cur[w].done is None and not isinstance(cur[w], mc.Wait)
                   and not (isinstance(cur[w], mc.GoTo) and cur[w].waiting) for w in kernel.WHO)
        still = 0 if progressed or busy else still + 1
        if all(not seq.get(w) and (cur[w].done is not None or isinstance(cur[w], mc.Wait)) for w in kernel.WHO):
            end_note = f"第 {(g.t - t0) * 0.2:.1f} 秒写的步子都做完了"
            break
        if still >= SEQ_STALL:
            stuck = "；".join(f"{tag[w]}在「{cur[w].name}」" for w in kernel.WHO if cur[w].done is None)
            end_note = f"第 {(g.t - t0) * 0.2:.1f} 秒卡住了：{SEQ_STALL * 0.2:.0f} 秒谁都没进展（{stuck}）"
            break
    if end_note is None:
        end_note = f"推了 {SEQ_BEATS * 0.2:.0f} 秒还没做完"
    if len(lines) > SEQ_LINES:
        lines = lines[:20] + ["   …（中间省掉了）"] + lines[-(SEQ_LINES - 21):]
    out = [head, "（从现在起两个人同时照各自的步子做；身体和真的一样：自己找路、走岔了重找、暂时去不了就原地等"
           + (f"；{tag[o]}没写步子，照她手上的动作做完、然后站着" if o not in seq else "") + "）"]
    out.append("结局：" + end_note)             # 结论放前面：几十行经过看完才知道会不会困死，太晚
    if "死了" not in end_note and "过关" not in end_note:
        out.append("跑完：" + "；".join(f"{tag[w]}在 列 {g.p[w]['x']:.1f} 行 {g.p[w]['y']:.1f}"
                                      for w in (me, o)))
        out += _reach_lines(g, me)
    out.append("具体经过：")
    out += ["  " + x for x in lines]
    if bad:
        out.append("（没认出的步子，跳过了：" + "；".join(bad) + "）")
    return "\n".join(out)


def emit_line(me, q):
    return f"  🤔 {NAME[me]} 想：{text_of(q)}"
