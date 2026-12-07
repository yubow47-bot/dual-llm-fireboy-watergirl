"""眼睛：把“人一眼就能看出来的东西”说出来。只说看得见的事实，不说该怎么走。

  around(st, who)   “你身边”：头顶、脚下、左右两边各有什么，几样东西在你哪个方向、中间隔没隔墙。
  motion / gadgets  什么在动、机关现在什么样（不说哪个机关连着哪块平台）。
  topology(st, who) 地形拓扑：长竖墙在哪、谁和谁被隔开、长横墙、会动平台的轨迹。
  runs(st, who)     全图按行分段写。
  picture(st, who, path)  每个念头附的一张全图（PNG）。
"""
import math
import random

import kernel
from common import OTHER, SEEN

SOLID = {"1"}
SLOPE = {"-1", "-2", "-3", "-4"}
FLOOR_SLOPE = {"-1", "-2"}      # ◣ ◢ 地面斜坡：斜面朝上，能走上走下
CEIL_SLOPE = {"-3", "-4"}       # ◥ ◤ 天花板斜坡：斜面朝下，从下面顶不上去（顶面是平的，可以从上面站）
STAND = ("墙", "地面斜坡", "天花板斜坡", "平台")   # 落在这些东西上面能站住
POOL = {"5": "水", "51": "水", "52": "水", "6": "岩浆", "61": "岩浆", "62": "岩浆",
        "7": "毒", "71": "毒", "72": "毒"}
ITEM = {"fire": "书", "water": "饭团"}     # 原版的红钻、蓝钻：小克捡书，大肥鱼捡饭团（只是换个叫法，规则不变）
ONE = {"fire": "一本书", "water": "一个饭团"}
SCAN = 24                 # 左右最远看 24 格


def _cell(v):
    return int(math.floor(v + 0.5))


def _tile(st, c, r):
    if 0 <= r < st.h and 0 <= c < st.w:
        return st.grid[r][c]
    return "1"


def _plat_at(st, c, r):
    for p in st.platforms + [s for _i, s, _o in st.hanging()]:
        x, y = p["body"].position
        if abs(y - r) < 0.6 and x - p["hw"] - 0.1 <= c <= x + p["hw"] + 0.1:
            return True
    return False


def plat_heading(pl):
    """会动的平台正往哪边走（还没走到头）：(“上/下/左/右”, 还差几格)；停着返回 (None, 0)。
    眼睛（什么在动、机关）和旁白（narrate：开始动了 / 停住了）都用这一个。"""
    rem = (pl["travel"] if pl["on"] else 0.0) - pl["disp"]
    if abs(rem) <= 0.01:
        return None, 0.0
    ax, ay = pl["axis"]
    sgn = 1 if rem > 0 else -1
    return ("下" if ay * sgn > 0 else "上" if ay * sgn < 0 else "右" if ax * sgn > 0 else "左"), abs(rem)


LEVER_NAMES = "甲乙丙丁戊己庚辛"
PLAT_NAMES = "ABCDEFGHJK"


def gadget_names(g):
    """拉杆、会动的平台的固定名字（拉杆甲乙丙、平台 A/B/C），一局到底不变，所有地方（菜单、机关、见闻、旁白、想一想）都用它。
    拉杆和平台都按固定位置排序；平台名称再用独立、稳定的排列分配，不按内核配对顺序命名。
    尽量避免拉杆和所连平台拿到同序号的名字，避免名字本身暗示配对。返回 (拉杆名列表, 平台名列表)，下标同 g.levers / g.platforms。"""
    cache = getattr(g, "_gadget_names", None)
    if cache is not None:
        return cache
    nl, npl = len(g.levers), len(g.platforms)
    lrank = {i: r for r, i in enumerate(sorted(range(nl), key=lambda i: (g.levers[i]["x"], g.levers[i]["y"])))}
    porder = sorted(range(npl), key=lambda j: (-g.platforms[j]["home"][0], g.platforms[j]["home"][1]))
    prank = {j: r for r, j in enumerate(porder)}
    pairs = [(i, next((j for j, p in enumerate(g.platforms) if p is lv.get("platform")), None))
             for i, lv in enumerate(g.levers)]
    pairs = [(i, j) for i, j in pairs if j is not None]
    seed = "|".join(f"{g.platforms[j]['home'][0]:.2f},{g.platforms[j]['home'][1]:.2f}"
                    for j in porder)
    rng = random.Random(seed)
    label_order = list(range(npl))
    best_conflicts = sum(lrank[i] == prank[j] for i, j in pairs if lrank[i] < npl)
    for _ in range(max(64, npl * 16)):
        candidate = list(range(npl))
        rng.shuffle(candidate)
        conflicts = sum(lrank[i] == candidate[prank[j]] for i, j in pairs if lrank[i] < npl)
        if conflicts < best_conflicts:
            label_order, best_conflicts = candidate, conflicts
        if conflicts == 0:
            label_order = candidate
            break
    cache = ([LEVER_NAMES[lrank[i]] for i in range(nl)],
             [PLAT_NAMES[label_order[prank[j]]] for j in range(npl)])
    try:
        g._gadget_names = cache
    except AttributeError:
        pass
    return cache


def lever_label(g, i):
    """“拉杆乙（列 13 行 21）”：名字是认人的，坐标留着当位置。"""
    lv = g.levers[i]
    return f"拉杆{gadget_names(g)[0][i]}（列 {_cell(lv['x'])} 行 {_cell(lv['y'])}）"


def plat_label(g, i, now=False):
    """“平台B”；now=True 带上它这一刻在哪儿：“平台B（现在在 列 16–19 行 13）”。"""
    nm = f"平台{gadget_names(g)[1][i]}"
    if not now:
        return nm
    pl = g.platforms[i]
    x, y = pl["body"].position
    return f"{nm}（现在在 列 {_cell(x - pl['hw'] + 0.5)}–{_cell(x + pl['hw'] - 0.5)} 行 {_cell(y)}）"


def hang_name(s):
    """吊在滑轮上的一块平台现在在哪（列的范围 + 行）。"""
    x, y = s["body"].position
    return f"列 {_cell(x - s['hw'] + 0.5)}–{_cell(x + s['hw'] - 0.5)} 行 {_cell(y)}"


def _kind(st, c, r):
    t = _tile(st, c, r)
    if t in SOLID:
        return "墙"
    if t in FLOOR_SLOPE:
        return "地面斜坡"
    if t in CEIL_SLOPE:
        return "天花板斜坡"
    if t in POOL:
        return POOL[t]
    if _plat_at(st, c, r):
        return "平台"
    return "空"


def _blocked(st, x0, y0, x1, y1):
    """两点连线中间有没有墙（斜坡也算挡）。"""
    n = int(max(abs(x1 - x0), abs(y1 - y0)) * 3) + 1
    for i in range(1, n):
        x, y = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n
        if _tile(st, _cell(x), _cell(y)) in SOLID:
            return True
    return False


def _side(st, c, r, step):
    """沿着脚下这一层往一边看：一路是什么地，直到撞墙或看到 16 格。"""
    word = "右" if step > 0 else "左"
    out, k, cc = [], 0, c
    while k < SCAN:
        cc += step
        k += 1
        here = _kind(st, cc, r)
        if here == "墙":
            out.append(f"往{word}走 {k - 1} 格就是墙" if k > 1 else f"{word}边紧挨着墙")
            # 墙有多高：从墙往上数到空
            up = 0
            while _kind(st, cc, r - up - 1) == "墙" and up < 6:
                up += 1
            if up < 6:
                out[-1] += f"（这堵墙比你脚下高 {up + 1} 格，墙顶上面是空的）" if up < 3 else f"（墙有 {up + 1} 格多高）"
            return "；".join(out)
        if here == "地面斜坡":
            up = (_tile(st, cc, r) == "-2") == (step > 0)     # ◢ 往右是上坡，◣ 往左是上坡
            out.append(f"列 {cc} 是地面斜坡，往{word}走是{'上坡' if up else '下坡'}")
            return "；".join(out)
        if here == "天花板斜坡":
            out.append(f"列 {cc} 是天花板斜坡（斜着的墙，过不去也爬不上去）")
            return "；".join(out)
        below = _kind(st, cc, r + 1)
        if below in ("岩浆", "水", "毒"):
            a = cc
            while _kind(st, cc + step, r + 1) == below and abs(cc - c) < SCAN + 6:
                cc += step
            lo, hi = sorted((a, cc))
            nxt = _kind(st, cc + step, r + 1)
            out.append(f"列 {lo}–{hi} 地上是{below}（宽 {hi - lo + 1} 格），"
                       f"{'对面是地面' if nxt in STAND else '对面也不是地面'}")
            k = abs(cc - c)
            if len(out) >= 3:
                return "；".join(out)
            continue
        if below == "空":
            depth = 0
            while _kind(st, cc, r + 2 + depth) == "空" and depth < 20:
                depth += 1
            land = _kind(st, cc, r + 2 + depth)
            out.append(f"列 {cc} 地面断了，往下掉 {depth + 1} 格落到{'地面' if land in STAND else land}")
            return "；".join(out)
    if not out:
        out.append(f"往{word} {SCAN} 格内都是平地")
    return "；".join(out)


def _rel(dx, dy):
    v = f"往上 {-dy:.0f} 格" if dy < -0.5 else f"往下 {dy:.0f} 格" if dy > 0.5 else "同一层"
    if abs(dx) <= 0.5:
        return ("正上方" + v[2:]) if dy < -0.5 else ("正下方" + v[2:]) if dy > 0.5 else "就在你这儿"
    h = f"往右 {dx:.0f} 格" if dx > 0 else f"往左 {-dx:.0f} 格"
    return f"{h}、{v}"


def around(st, who):
    p = st.p[who]
    c, r = _cell(p["x"]), _cell(p["y"])
    lines = []
    # 头顶
    up = 0
    while _kind(st, c, r - up - 1) in ("空",) and up < 12:
        up += 1
    roof = _kind(st, c, r - up - 1)
    lines.append(f"头顶：往上 {up} 格是{roof}" if up < 12 else "头顶：上面很空")
    # 脚下
    if p["ground"]:
        lines.append(f"脚下：{_kind(st, c, r + 1).replace('空', '平台').replace('墙', '地面')}")
    else:
        depth = 0
        while _kind(st, c, r + 1 + depth) == "空" and depth < 25:
            depth += 1
        land = _kind(st, c, r + 1 + depth).replace('墙', '地面')
        lines.append(f"脚下：悬空，{'马上落到' + land if depth == 0 else f'往下 {depth} 格是{land}'}")
    if p["ground"]:
        lines.append("往右：" + _side(st, c, r, 1))
        lines.append("往左：" + _side(st, c, r, -1))
    else:                                   # 在空中：说落地那一层的左右是什么
        land_r = r
        while _kind(st, c, land_r + 1) == "空" and land_r - r < 25:
            land_r += 1
        lines.append("落地后往右：" + _side(st, c, land_r, 1))
        lines.append("落地后往左：" + _side(st, c, land_r, -1))
    # 东西在哪个方向，中间隔没隔墙
    things = []
    for lv in st.levers:
        things.append(("拉杆", lv["x"], lv["y"]))
    for bt in st.buttons:
        things.append(("按钮", bt["x"], bt["y"]))
    d = st.doors[who]
    things.append(("你的门", d["x"], d["y"] + 0.5))
    o = OTHER[who]
    things.append((SEEN[o], st.p[o]["x"], st.p[o]["y"]))
    gems = [f.userData["pos"] for f in st.gem_fix if f.userData["gem"] == who]
    if gems:
        g = min(gems, key=lambda q: (q[0] - p["x"]) ** 2 + (q[1] - p["y"]) ** 2)
        things.append((f"离你最近的{ITEM[who]}", g[0], g[1]))
    for name, x, y in things:
        wall = _blocked(st, p["x"], p["y"], x, y)
        lines.append(f"{name}：{_rel(x - p['x'], y - p['y'])}，{'中间隔着墙' if wall else '中间没有墙挡着'}")
    return "\n".join(lines)


def _move(vx, vy, ground):
    """一个东西正怎么动：方向、每秒几格、在不在空中。"""
    bits = []
    if abs(vx) >= 0.3:
        bits.append(f"往{'右' if vx > 0 else '左'}，每秒 {abs(vx):.0f} 格")
    if not ground:
        bits.append("在空中" + ("往上冲" if vy < -0.5 else "往下落" if vy > 0.5 else ""))
    return "，".join(bits)


def motion(st, who, near=False):
    """什么在动（向量的样子：往哪、多快、还要多久停）。near=True 只说眼前一块（队友不管多远都说）。"""
    p = st.p[who]
    out = []

    def close(x, y):
        return not near or (abs(x - p["x"]) <= 12 and -7 <= y - p["y"] <= 4)

    o = OTHER[who]
    q = st.p[o]
    out.append(f"{SEEN[o]}：" + (_move(q["vx"], q["vy"], q["ground"]) or "站着没动"))
    if not p["ground"]:
        out.append("你：" + _move(0, p["vy"], False))
    for pl in st.platforms:
        d, rem = plat_heading(pl)
        if d is None:
            continue
        x, y = pl["body"].position
        if close(x, y):
            out.append(f"平台（列 {x:.0f} 行 {y:.0f}）：往{d}走，每秒 {kernel.PLATFORM_SPEED:g} 格，"
                       f"约 {rem / kernel.PLATFORM_SPEED:.1f} 秒后停住")
    for bx in st.boxes:
        b = bx["body"]
        vx, vy = b.linearVelocity
        if abs(vx) < 0.3 and abs(vy) < 0.3:
            continue
        x, y = b.position
        if close(x, y):
            out.append(f"箱子（列 {x:.0f} 行 {y:.0f}）：" + (_move(vx, vy, abs(vy) < 0.3) or "在动"))
    for _i, s, _o in st.hanging():
        vy = s["body"].linearVelocity[1]
        x, y = s["body"].position
        if abs(vy) >= 0.3 and close(x, y):
            out.append(f"吊在滑轮上的平台（{hang_name(s)}）：往{'下' if vy > 0 else '上'}走，每秒 {abs(vy):.0f} 格")
    return "\n".join(out)


def gadgets(st, who, near=False):
    """机关现在什么样（屏幕上一眼看得到的）：拉杆倒向哪边、按钮有没有被压着、平台停着还是在动。
    不说哪个机关连着哪块平台。near=True 只说眼前一块。"""
    p = st.p[who]

    def close(x, y):
        return not near or (abs(x - p["x"]) <= 12 and -7 <= y - p["y"] <= 4)

    out = []
    for i, lv in enumerate(st.levers):
        if close(lv["x"], lv["y"]):
            out.append(f"{lever_label(st, i)}：倒向{'右' if lv['lean'] > 0 else '左'}")
    for bt in st.buttons:
        if close(bt["x"], bt["y"]):
            out.append(f"按钮（列 {_cell(bt['x'])} 行 {_cell(bt['y'])}）：" + ("被压着（按下去了）" if bt["down"] else "没被压着"))
    for i, pl in enumerate(st.platforms):
        x, y = pl["body"].position
        if not close(x, y):
            continue
        d, _rem = plat_heading(pl)
        where = f"{plat_label(st, i)}（列 {_cell(x - pl['hw'] + 0.5)}–{_cell(x + pl['hw'] - 0.5)} 行 {_cell(y)}）："
        out.append(where + (f"正在往{d}动" if d else "停着"))
    for pl in st.pulleys:
        a, b = pl["sides"]
        if not any(close(*s["body"].position) for s in (a, b)):
            continue

        def state(s):
            vy = s["body"].linearVelocity[1]
            return "停着" if abs(vy) < 0.3 else f"正在往{'下' if vy > 0 else '上'}动"
        out.append(f"滑轮（两块平台吊在同一根绳子上，绳子绕过顶上的轮子）：一块在 {hang_name(a)}，{state(a)}；"
                   f"另一块在 {hang_name(b)}，{state(b)}")
    return "\n".join(out)


# ---------------- 地形拓扑（人一眼看出来的几何：墙在哪、谁和谁隔开、平台怎么走） ----------------
MIN_WALL = 6              # 一列里连着这么多行实心才算“竖墙”
MIN_LEDGE = 7             # 一行里连着这么多列实心才算“长横墙”
WALL_SLACK = 4            # 墙顶／墙底往外找几行，看哪一层能横着过去
MAX_WALLS = 6             # 最多写几段竖墙（多得写不下时只说前面几段）
MAX_LEDGES = 12           # 最多写几段长横墙


def _tname(t):
    """地图符号叫什么（只看格子，不看会在动的平台）。"""
    if t in SOLID:
        return "墙"
    if t in FLOOR_SLOPE:
        return "地面斜坡"
    if t in CEIL_SLOPE:
        return "天花板斜坡"
    return POOL.get(t, "空")


def _free(st, c, r):
    """这一格人能不能站得下：脚下这格和上面一格都不是实心（人身高 1.6 格）。"""
    return (1 <= r < st.h - 1 and 1 <= c < st.w - 1
            and st.grid[r][c] not in SOLID and st.grid[r - 1][c] not in SOLID)


def _segments(st, c):
    """这一列的实心段：[(起行, 止行, (缝的行号…)), …]。
    中间只空一格的缝并进同一段：人 1.6 格高，1 格高的缝钻不过去（平台钻得过去）。"""
    runs, r = [], 1
    while r < st.h - 1:
        if st.grid[r][c] in SOLID:
            a = r
            while r < st.h - 1 and st.grid[r][c] in SOLID:
                r += 1
            runs.append([a, r - 1, []])
        else:
            r += 1
    out = []
    for a, b, holes in runs:
        if out and a - out[-1][1] == 2:
            out[-1][2].append(a - 1)
            out[-1][1] = b
        else:
            out.append([a, b, holes])
    return [(a, b, tuple(h)) for a, b, h in out]


def _static(st):
    """只看地图算出来的：主竖墙、长横墙、能站人的空地连通块。算一次就存在 st._topo_walls 上。
    只跟 st.grid 有关；开新的一局（重新 load）会换一个 Game，缓存自然跟着换。"""
    topo = getattr(st, "_topo_walls", None)
    if topo:
        return topo
    cols = {}
    for c in range(1, st.w - 1):
        segs = tuple(s for s in _segments(st, c)
                     if s[1] - s[0] + 1 - len(s[2]) >= MIN_WALL)
        if segs:
            cols[c] = segs
    walls, c = [], 1
    while c < st.w - 1:                       # 相邻几列的实心段一样，就算同一堵墙（墙有宽度）
        segs = cols.get(c)
        if not segs:
            c += 1
            continue
        a = c
        while cols.get(c + 1) == segs:
            c += 1
        walls.append((a, c, segs))
        c += 1
    ledges = []
    for r in range(1, st.h - 1):
        runs, x = [], 1
        while x < st.w - 1:
            if st.grid[r][x] in SOLID:
                b = x
                while x < st.w - 1 and st.grid[r][x] in SOLID:
                    x += 1
                if x - b >= MIN_LEDGE:
                    runs.append((b, x - 1))
            else:
                x += 1
        if runs:
            if ledges and ledges[-1][1] == r - 1 and ledges[-1][2] == tuple(runs):
                ledges[-1] = (ledges[-1][0], r, tuple(runs))
            else:
                ledges.append((r, r, tuple(runs)))
    label = [[0] * st.w for _ in range(st.h)]     # 空地连通块编号（0 = 站不下人）
    n = 0
    for r in range(1, st.h - 1):
        for x in range(1, st.w - 1):
            if label[r][x] or not _free(st, x, r):
                continue
            n += 1
            label[r][x] = n
            todo = [(x, r)]
            while todo:
                cx, cy = todo.pop()
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if not label[ny][nx] and _free(st, nx, ny):
                        label[ny][nx] = n
                        todo.append((nx, ny))
    topo = st._topo_walls = {"walls": walls, "ledges": ledges, "label": label}
    return topo


def _bypass(st, lab, a, b, top, bot):
    """这一堵墙往上／往下哪一层能横着过去：(行号, 上/下) 或 None。
    靠着地图边界的墙只有一边有空地，绕过去就从墙头／墙脚走。"""
    sides = [c for c in (a - 1, b + 1) if 1 <= c <= st.w - 2]
    if not sides:
        return None
    span = range(max(a, 1), min(b, st.w - 2) + 1)
    for way, rows in (("上", range(top - 1, max(top - WALL_SLACK, 1) - 1, -1)),
                      ("下", range(bot + 1, min(bot + WALL_SLACK, st.h - 2) + 1))):
        for r in rows:
            if (all(_free(st, c, r) for c in span) and all(lab[r][c] for c in sides)
                    and len({lab[r][c] for c in sides}) == 1):
                return r, way
    return None


def _one_wall(st, lab, a, b, top, bot, holes):
    name = f"列 {a}" if a == b else f"列 {a}–{b}"
    out = f"· {name} 竖墙：行 {top}–{bot} 共 {bot - top + 1 - len(holes)} 行实心"
    if holes:
        out += (f"，只在 行 {'、'.join(str(h) for h in holes)} 留 1 格高的空当"
                f"（人 1.6 格高，钻不过去）")
    by = _bypass(st, lab, a, b, top, bot)
    if by:
        r, way = by
        what = ""
        for c in range(a, b + 1):
            t = _tname(st.grid[r][c])
            if t != "空":
                what = "那格是" + t
                break
        out += (f"；左右不通，要横着过去得走到 行 {r} 那一层"
                f"（{'墙顶上方' if way == '上' else '墙底下方'}{what or '那格是空的'}）")
    else:
        out += "；左右不通，墙顶上面和墙底下面几行也都绕不过去"
    return out


def _span(x, hw):
    return _cell(x - hw + 0.5), _cell(x + hw - 0.5)


def _cols(lo, hi):
    return f"列 {lo}" if lo == hi else f"列 {lo}–{hi}"


def _spans(cols):
    """一串列号写成“列 19、列 21–23”这样。"""
    out, a = [], None
    for c in cols:
        if a is None:
            a = b = c
        elif c == b + 1:
            b = c
        else:
            out.append(_cols(a, b))
            a = b = c
    if a is not None:
        out.append(_cols(a, b))
    return "、".join(out)


def _plat_line(st, p, j=0):
    """一块会动的平台：现在在哪、能挪到哪、人站上去跟不跟得过去。"""
    x, y = p["body"].position
    hx, hy = p["home"]
    ax, ay = p["axis"]
    tr = p["travel"]
    ex, ey = hx + ax * tr, hy + ay * tr
    lo, hi = _span(min(max(x, 1 + p["hw"]), st.w - 2 - p["hw"]), p["hw"])
    elo, ehi = _span(ex, p["hw"])
    if not ax:                                  # 竖直上下
        return (f"· {plat_label(st, j)}（会动的平台，竖直 {abs(tr):g} 格）：{_cols(lo, hi)} 行 {_cell(y)}"
                f" → 行 {_cell(ey)}")
    out = f"· {plat_label(st, j)}（会动的平台，水平 {abs(tr):g} 格）：{_cols(lo, hi)} 行 {_cell(y)}"
    if elo < 1 or ehi > st.w - 2:               # 有的平台一直挪到地图外面
        out += f" → 一直挪到地图{'右' if tr > 0 else '左'}边外面"
    else:
        out += f" → {_cols(elo, ehi)} 行 {_cell(ey)}"

    # 人站在平台上跟着走，头顶会不会撞墙（人身高 1.6 格，身子在平台顶上面那两行）
    rows = range(max(1, int(math.floor(y - p["hh"] - 1.6))),
                 min(st.h - 2, int(math.floor(y - p["hh"]))) + 1)
    cl, cr = max(1, min(lo, elo)), min(st.w - 2, max(hi, ehi))
    hit = [(c, r) for c in range(cl, cr + 1) for r in rows if st.grid[r][c] in SOLID]
    if hit:
        cs = [c for c, _r in hit]
        rs = [r for _c, r in hit]
        span_r = f"行 {min(rs)}" if min(rs) == max(rs) else f"行 {min(rs)}–{max(rs)}"
        out += (f"；人站在上面跟着走，会在 {_cols(min(cs), max(cs))} {span_r} "
                f"被实心墙挡住，跟不过去")
    pr = min(st.h - 2, max(1, _cell(y)))
    own = [c for c in range(cl, cr + 1) if st.grid[pr][c] in SOLID]
    if own:
        where = (_cols(own[0], own[-1]) if own == list(range(own[0], own[-1] + 1))
                 else "、".join(f"列 {c}" for c in own))
        out += f"；平台自己从 {where} 的实心里穿过，人不跟着穿"
    return out


def _cell_free(st, lab, c, r):
    """离这个坐标最近的一格能站人的空地（人可能正跳在半空）。"""
    for d in range(0, 3):
        for dx in range(-d, d + 1):
            for dy in range(-d, d + 1):
                x, y = c + dx, r + dy
                if 1 <= y < st.h - 1 and 1 <= x < st.w - 1 and lab[y][x]:
                    return (x, y)
    return None


def _walk(st, a, b):
    """只走能站人的空地，从 a 到 b 最短的一条路：(路上最高的行, 最低的行) 或 None。"""
    if not a or not b:
        return None
    if a == b:
        return a[1], a[1]
    prev, todo, i = {a: None}, [a], 0
    while i < len(todo):
        cur = todo[i]
        i += 1
        if cur == b:
            break
        x, y = cur
        for nb in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if nb not in prev and _free(st, nb[0], nb[1]):
                prev[nb] = cur
                todo.append(nb)
    if b not in prev:
        return None
    rows, cur = [], b
    while cur is not None:
        rows.append(cur[1])
        cur = prev[cur]
    return min(rows), max(rows)


def topology(st, who):
    """客观、零剧透的 2D 空间拓扑结构描述（人类看图 0.1 秒一眼看出的几何事实：
    长竖墙隔断、连通区域、可站层、平台轨迹）。全部从 map/平台的数据现算，不写攻略。"""
    topo = _static(st)
    lab = topo["label"]
    lines = []
    for a, b, segs in topo["walls"][:MAX_WALLS]:
        for top, bot, holes in segs:
            lines.append(_one_wall(st, lab, a, b, top, bot, holes))
    if not topo["walls"]:
        lines.append("· 没有贯通的长竖墙：左右之间没有把地图切成两半的墙。")
    if topo["ledges"]:
        bits = []
        for r0, r1, runs in topo["ledges"][:MAX_LEDGES]:
            rs = f"行 {r0}" if r0 == r1 else f"行 {r0}–{r1}"
            bits.append(rs + " " + "、".join(_cols(x, y) for x, y in runs))
        lines.append("· 长横墙（多半是地板／天花板）：" + "；".join(bits))

    o = OTHER[who]
    me, her_p = st.p[who], st.p[o]
    c1, r1 = _cell(me["x"]), _cell(me["y"])
    c2, r2 = _cell(her_p["x"]), _cell(her_p["y"])
    s1, s2 = _cell_free(st, lab, c1, r1), _cell_free(st, lab, c2, r2)
    wall_cols = sorted({c for a, b, _s in topo["walls"] for c in range(a, b + 1)})
    lo_c, hi_c = min(c1, c2), max(c1, c2)
    b1 = [c for c in range(lo_c + 1, hi_c) if 0 <= r1 < st.h and st.grid[r1][c] in SOLID]
    b2 = [c for c in range(lo_c + 1, hi_c) if 0 <= r2 < st.h and st.grid[r2][c] in SOLID]
    pos = f"你（列 {c1} 行 {r1}）和{SEEN[o]}（列 {c2} 行 {r2}）"
    walk = _walk(st, s1, s2)
    tail = (f"两边的空腔最近在 行 {walk[0]} 才连起来（往上 {max(r1, r2) - walk[0]} 格）。"
            if walk else "")
    if walk is None:
        lines.append(f"· {pos}：中间的空地一点都不连着，谁也走不到谁那边。")
    elif not (b1 or b2):
        lines.append(f"· {pos}：中间没有竖墙挡着，两边的空腔是连着的。")
    elif r1 == r2:
        lines.append(f"· {pos}：横着被 {_spans(b1)} 的实心墙隔开，过不去；" + tail)
    else:
        bits = []
        if b1:
            bits.append(f"你那边 行 {r1} 往{'右' if c1 < c2 else '左'}到 {_spans(b1)} 是实心")
        if b2:
            bits.append(f"她那边 行 {r2} 往{'左' if c1 < c2 else '右'}到 {_spans(b2)} 是实心")
        lines.append(f"· {pos}：不在一个高度上，横着中间隔着实心（" + "；".join(bits) + "）；" + tail)
    for r in range(min(r1, r2) + 1, max(r1, r2)):      # 上下之间有没有一整段实心把两人隔开
        if not (0 <= r < st.h and (st.grid[r][c1] in SOLID or st.grid[r][c2] in SOLID)):
            continue
        cc = c1 if st.grid[r][c1] in SOLID else c2
        a = b = cc
        while a - 1 > 0 and st.grid[r][a - 1] in SOLID:
            a -= 1
        while b + 1 < st.w - 1 and st.grid[r][b + 1] in SOLID:
            b += 1
        if a <= min(c1, c2) and max(c1, c2) <= b:     # 这段地板正好横在两人头顶／脚下
            lines.append(f"· 你和她的上下之间隔着 行 {r} 那一层实心（{_cols(a, b)}，两头才空）")
            break

    doors = []
    for w, name, pc, prow in ((who, "你的门", s1, r1), (o, f"{SEEN[o]}的门", s2, r2)):
        d = st.doors[w]
        dc, dr = _cell(d["x"]), _cell(d["y"])
        pcol = pc[0] if pc else (_cell(me["x"]) if w == who else c2)
        cross = [c for c in wall_cols
                 if min(dc, pcol) < c < max(dc, pcol)
                 and ((0 <= dr < st.h and st.grid[dr][c] in SOLID)
                      or (0 <= prow < st.h and st.grid[prow][c] in SOLID))]
        you2 = "你" if w == who else "她"
        dy = dr - prow
        rel = (f"{you2}上方 {-dy:.0f} 格" if dy < -1
               else f"{you2}下方 {dy:.0f} 格" if dy > 1 else f"{you2}这一层")
        if cross:
            doors.append(f"{name}（列 {dc} 行 {dr}）：在{rel}，在 "
                         f"{'、'.join(f'列 {c}' for c in cross)} 的墙另一边")
        else:
            doors.append(f"{name}（列 {dc} 行 {dr}）：在{rel}，和{you2}之间没有竖墙挡着")
    lines.append("· " + "；".join(doors))

    for j, p in enumerate(st.platforms):
        lines.append(_plat_line(st, p, j))
    if st.pulleys:
        bits = ["一块在 " + hang_name(pl["sides"][0]) + "，另一块在 " + hang_name(pl["sides"][1])
                for pl in st.pulleys]
        lines.append("· 滑轮（两块吊在同一根绳上，一边下去另一边就上来）：" + "；".join(bits))
    return "\n".join(lines)


RUN_NAMES = {"#": "实心", ".": "空", "◣": "地面斜坡◣", "◢": "地面斜坡◢", "◤": "天花板斜坡◤", "◥": "天花板斜坡◥",
             "~": "水", "^": "岩浆", "%": "绿色毒池", "r": "书", "b": "饭团", "F": "红门", "W": "蓝门",
             "L": "拉杆", "B": "按钮", "X": "箱子", "=": "会动的平台"}


def runs(st, who):
    """全图按行分段写：每一行从左到右分成一段一段，写出每段是什么、占哪几列（不用自己数第几个字符）。"""
    names = dict(RUN_NAMES)
    me, other = ("f", "w") if who == "fire" else ("w", "f")
    names[me] = "你"
    names[other] = SEEN[OTHER[who]]
    names["F"] = "红门（你的）" if who == "fire" else "红门（她的）"
    names["W"] = "蓝门（你的）" if who == "water" else "蓝门（她的）"
    names["r"] = "书（你的）" if who == "fire" else "书（她的）"
    names["b"] = "饭团（你的）" if who == "water" else "饭团（她的）"
    rows = [ln[4:] for ln in kernel.render(st).splitlines() if ln.startswith("行")]
    out = ["全图（每一行从左到右分成一段一段，写出每段是什么、占哪几列；行号从上往下 0–28，列号从左往右 0–38）："]
    for r, line in enumerate(rows):
        segs, a = [], 0
        for c in range(1, len(line) + 1):
            if c == len(line) or line[c] != line[a]:
                name = names.get(line[a], line[a])
                segs.append(f"列 {a} {name}" if c - 1 == a else f"列 {a}–{c - 1} {name}")
                a = c
        out.append(f"行 {r}：" + "，".join(segs))
    return "\n".join(out)


# ---------------- 全图（每个念头附一张） ----------------
def picture(st, who, path, cell=22, texts=()):
    from PIL import Image, ImageDraw, ImageFont
    W, H = st.w * cell, st.h * cell
    pad = 26
    img = Image.new("RGB", (W + pad, H + pad), (14, 16, 20))
    dr = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 12)
        big = ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", 13)
    except OSError:
        font = big = ImageFont.load_default()
    col = {"墙": (60, 64, 76), "地面斜坡": (96, 104, 128), "天花板斜坡": (52, 56, 70),
           "水": (40, 110, 200), "岩浆": (210, 70, 40),
           "毒": (90, 170, 60)}
    ox, oy = pad, pad

    def box(c, r):
        return [ox + c * cell, oy + r * cell, ox + (c + 1) * cell - 1, oy + (r + 1) * cell - 1]

    for r in range(st.h):
        for c in range(st.w):
            t = st.grid[r][c]
            k = ("墙" if t in SOLID else "地面斜坡" if t in FLOOR_SLOPE else
                 "天花板斜坡" if t in CEIL_SLOPE else POOL.get(t))
            if k in ("地面斜坡", "天花板斜坡"):
                x0, y0, x1, y1 = box(c, r)
                tri = {"-1": [(x0, y0), (x0, y1), (x1, y1)], "-2": [(x1, y0), (x0, y1), (x1, y1)],
                       "-3": [(x0, y0), (x1, y0), (x1, y1)], "-4": [(x0, y0), (x1, y0), (x0, y1)]}[t]
                dr.polygon(tri, fill=col[k])
            elif k:
                dr.rectangle(box(c, r), fill=col[k])
    for i in range(0, st.w, 5):
        dr.text((ox + i * cell + 2, 4), str(i), fill=(150, 150, 160), font=font)
    for i in range(0, st.h, 5):
        dr.text((2, oy + i * cell + 4), str(i), fill=(150, 150, 160), font=font)
    for f in st.gem_fix:
        ud = f.userData
        x, y = ox + (ud["pos"][0] + .5) * cell, oy + (ud["pos"][1] + .5) * cell
        dr.polygon([(x, y - 6), (x + 6, y), (x, y + 6), (x - 6, y)],
                   fill=(255, 90, 90) if ud["gem"] == "fire" else (80, 170, 250))
    for w2, c2, lab in (("fire", (255, 120, 70), "红门"), ("water", (80, 170, 250), "蓝门")):
        d = st.doors[w2]
        x0, y0, x1, y1 = box(d["x"], d["y"] + 0.5)
        dr.rectangle([x0, y0 - cell, x1, y1], outline=c2, width=3)
        dr.text((x0 - 2, y0 - cell - 16), lab, fill=c2, font=font)
    for lv in st.levers:
        x, y = ox + (lv["x"] + .5) * cell, oy + (lv["y"] + .5) * cell
        dr.rectangle([x - 8, y + 4, x + 8, y + 9], fill=(200, 160, 40))
        dr.line([x, y + 5, x + 9 * lv["lean"], y - 9], fill=(255, 212, 71), width=3)
        dr.text((x - 12, y - 24), "拉杆", fill=(255, 212, 71), font=font)
    for bt in st.buttons:
        x, y = ox + (bt["x"] + .5) * cell, oy + (bt["y"] + .5) * cell
        dr.rectangle([x - 9, y + 5, x + 9, y + 10], fill=(180, 110, 255))
        dr.text((x - 12, y - 12), "按钮", fill=(200, 160, 255), font=font)
    for p in st.platforms:
        x, y = p["body"].position
        dr.rectangle([ox + (x - p["hw"] + .5) * cell, oy + (y - p["hh"] + .5) * cell,
                      ox + (x + p["hw"] + .5) * cell, oy + (y + p["hh"] + .5) * cell + 3],
                     fill=(140, 122, 85), outline=(200, 178, 122))
    for bx in st.boxes:
        x, y, h = bx["body"].position[0], bx["body"].position[1], bx["half"]
        dr.rectangle([ox + (x - h + .5) * cell, oy + (y - h + .5) * cell,
                      ox + (x + h + .5) * cell, oy + (y + h + .5) * cell], fill=(122, 90, 58))
    for pl in st.pulleys:                # 滑轮：顶上两个轮子之间一根绳，各垂下来吊着一块平台
        a, b = pl["sides"]
        (ax, ay), (bx_, by_) = a["anchor"], b["anchor"]
        dr.line([ox + (ax + .5) * cell, oy + (ay + .5) * cell, ox + (bx_ + .5) * cell, oy + (by_ + .5) * cell],
                fill=(200, 200, 200), width=1)
        for s in (a, b):
            x, y = s["body"].position
            sx, sy = s["anchor"]
            dr.line([ox + (sx + .5) * cell, oy + (sy + .5) * cell, ox + (x + .5) * cell, oy + (y + .5) * cell],
                    fill=(200, 200, 200), width=1)
            dr.rectangle([ox + (x - s["hw"] + .5) * cell, oy + (y - s["hh"] + .5) * cell,
                          ox + (x + s["hw"] + .5) * cell, oy + (y + s["hh"] + .5) * cell + 3],
                         fill=(140, 122, 85), outline=(230, 230, 230))
    for w2, c2 in (("fire", (255, 122, 69)), ("water", (77, 171, 247))):
        q = st.p[w2]
        x, y = ox + (q["x"] + .5) * cell, oy + (q["y"] + .5) * cell
        dr.ellipse([x - 9, y - 9, x + 9, y + 9], fill=c2, outline=(255, 255, 255), width=2)
        lab = "你" if w2 == who else SEEN[w2]
        dr.text((x - 8, y - 28), lab, fill=(255, 255, 255), font=big)
    for t in texts:                      # 墙上的提示字（原版有人走近才显示）
        tw = dr.textlength(t["text"], font=big)
        dr.text((ox + (t["col"] + .5) * cell - tw / 2, oy + t["row"] * cell), t["text"],
                fill=(240, 210, 120), font=big)
    img.save(path)
    return path
