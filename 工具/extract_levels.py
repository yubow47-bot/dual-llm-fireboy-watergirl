"""从原版《森林冰火人》(Forest Temple) 反编译出的 level.as 中提取全部关卡数据。

用法:
    python tools/extract_levels.py <level.as 路径> <输出目录>

输出:
    forest_levels.json        三个模式（adventure / puzzle / speed）全部关卡的格子与物件
    forest_adventure_01.txt   冒险模式第 1 关的字符预览图

坐标约定（与原版 Box2D 世界一致）:
    1 格 = 1 个物理单位 = 20 像素；格子 (col,row) 的中心就在 (col,row)；y 轴向下。
"""
import json
import re
import sys
from pathlib import Path

# 原版格子编码 → 含义
TILE_MEANING = {
    "0": "empty",
    "1": "wall",
    "-1": "slope_floor_down_right",   # 实心在左下，斜面从左上到右下
    "-2": "slope_floor_up_right",     # 实心在右下，斜面从左下到右上
    "-3": "slope_ceiling_right",      # 实心在右上（天花板斜角）
    "-4": "slope_ceiling_left",       # 实心在左上（天花板斜角）
    "5": "water_pool",                # 下半格是地面，上半格是水（致死传感器）
    "51": "water_pool_left_edge",
    "52": "water_pool_right_edge",
    "6": "lava_pool",
    "61": "lava_pool_left_edge",
    "62": "lava_pool_right_edge",
    "7": "poison_pool",               # 绿色毒水，两人都死
    "71": "poison_pool_left_edge",
    "72": "poison_pool_right_edge",
    "bd": "blue_diamond",             # 水人的钻石
    "rd": "red_diamond",              # 火人的钻石
    "gr": "silver_diamond",           # 解谜模式的通关钻石
}

# 预览图用的字符
TILE_CHAR = {
    "0": ".", "1": "#",
    "-1": "◣", "-2": "◢", "-3": "◥", "-4": "◤",
    "5": "~", "51": "~", "52": "~",
    "6": "^", "61": "^", "62": "^",
    "7": "%", "71": "%", "72": "%",
    "bd": "b", "rd": "r", "gr": "g",
}

MODE_RE = re.compile(r'(?:if|else if)\(param1 == "(\w+)"\)')
LEVEL_RE = re.compile(r'if\(param2 == (\d+)\)')
VAR_RE = re.compile(r'(_loc\d+_) = "(\w+)";')

VEC = r'new b2Vec2\(([-\d.]+),([-\d.]+)\)'


def vec(s):
    m = re.fullmatch(VEC, s.strip())
    return [float(m.group(1)), float(m.group(2))] if m else None


def split_args(s):
    """按顶层逗号拆参数（忽略括号内的逗号）。"""
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def parse_arg(a):
    v = vec(a)
    if v is not None:
        return v
    if a in ("true", "false"):
        return a == "true"
    if a.startswith('"'):
        return a.strip('"')
    try:
        return float(a)
    except ValueError:
        return a


CALLS = ["CreateFinish", "CreateSlidePlatform", "CreateLever", "CreatePusher",
         "CreateMovingBox", "CreateBall", "CreatePulley", "CreateRotPlatform",
         "CreateHangingPlatform", "CreateWind", "CreateJumper", "CreatRoman"]
CALL_RE = re.compile(r'(' + "|".join(CALLS) + r')\((.*)\);')
START_RE = re.compile(r'StartPos(Fire|Water) = ' + VEC + ';')


def parse(src):
    lines = src.splitlines()
    # 只扫描 level() 构造函数里的关卡定义段
    start = next(i for i, l in enumerate(lines) if 'if(param1 == "puzzle")' in l)
    end = next(i for i, l in enumerate(lines) if "bug()" in l)
    varmap = dict(VAR_RE.findall(src[:src.find('if(param1 == "puzzle")')]))

    levels, mode, cur = [], None, None
    for l in lines[start:end]:
        m = MODE_RE.search(l)
        if m:
            mode = m.group(1)
            if mode == "test":
                cur = {"mode": "test", "level": 0, "objects": []}
                levels.append(cur)
            continue
        m = LEVEL_RE.search(l)
        if m and mode != "test":
            cur = {"mode": mode, "level": int(m.group(1)), "objects": []}
            levels.append(cur)
            continue
        if cur is None:
            continue
        if "LevelArray = new Array(" in l:
            body = l.split("LevelArray = new Array(", 1)[1].rsplit(");", 1)[0]
            rows = re.findall(r'new Array\(([^)]*)\)', body)
            grid = []
            for r in rows:
                cells = []
                for c in r.split(","):
                    c = c.strip()
                    cells.append(varmap.get(c, c))
                grid.append(cells)
            cur["grid"] = grid
            continue
        m = START_RE.search(l)
        if m:
            cur["start_" + m.group(1).lower()] = [float(m.group(2)), float(m.group(3))]
            continue
        m = CALL_RE.search(l)
        if m:
            cur["objects"].append({"type": m.group(1),
                                   "args": [parse_arg(a) for a in split_args(m.group(2))]})
    return levels


def describe(obj):
    """把原版函数参数翻译成有名字的字段。"""
    t, a = obj["type"], obj["args"]
    if t == "CreateFinish":
        return {"kind": "exits", "fire_door": a[0], "water_door": a[1]}
    if t == "CreateSlidePlatform":
        return {"kind": "slide_platform", "center": a[0],
                "half_width": a[2], "half_height": a[1] * 0.8,
                "axis": a[3],
                # 原版关节的 body1 是平台，所以“关节位移 = -平台位移”。
                # 驱动打开时平台沿 axis 方向移动 travel 格，关闭时回原位。
                "travel": -a[4] if a[5] == 0 else [-a[5], -a[4]],
                "driver": a[7], "color": a[8], "extra_links": a[6]}
    if t == "CreateLever":
        # 原版参数 "l" 实际让杆头倒向右边（关节 body1 是拉杆，角度取反）
        return {"kind": "lever", "pos": a[0], "color": a[1],
                "initial_lean": "right" if a[2] == "l" else "left",
                "on_when_lean": "left" if a[3] == "r" else "right"}
    if t == "CreatePusher":
        return {"kind": "button", "pos": a[0], "color": a[2]}
    if t == "CreateMovingBox":
        return {"kind": "box", "center": a[0], "half_size": a[1]}
    return {"kind": t, "args": a}


def preview(lv):
    g = [[TILE_CHAR.get(c, "?") for c in row] for row in lv["grid"]]

    def put(p, ch):
        x, y = int(round(p[0])), int(round(p[1]))
        if 0 <= y < len(g) and 0 <= x < len(g[0]):
            g[y][x] = ch

    for o in lv["objects"]:
        d = describe(o)
        if d["kind"] == "exits":
            put(d["fire_door"], "F")
            put(d["water_door"], "W")
        elif d["kind"] == "slide_platform":
            cx, cy = d["center"]
            ch = "=" if d["driver"] == "lever" else "-"
            x0 = cx - d["half_width"] + 0.5
            x = x0
            while x < cx + d["half_width"]:
                put([x, cy], ch)
                x += 1
        elif d["kind"] == "lever":
            put(d["pos"], "L")
        elif d["kind"] == "button":
            put(d["pos"], "B")
        elif d["kind"] == "box":
            put(d["center"], "X")
    put(lv["start_fire"], "1")
    put(lv["start_water"], "2")
    w = len(g[0])
    ruler1 = "".join(str(i // 10) if i % 10 == 0 else " " for i in range(w))
    ruler2 = "".join(str(i % 10) for i in range(w))
    out = ["    " + ruler1, "    " + ruler2]
    for i, row in enumerate(g):
        out.append(f"{i:>3} " + "".join(row))
    return "\n".join(out)


NODE_ORDER = ["1_1", "1_2", "3_1", "1_3", "1_4", "3_2", "2_1", "1_5", "1_6", "1_7", "2_2", "3_3", "2_3",
              "3_5", "1_13", "3_6", "2_4", "1_14", "1_16", "2_5", "1_15", "1_17", "2_6", "1_10", "1_11",
              "3_4", "2_7", "1_12", "2_8", "1_8", "1_9", "2_9"]   # Game.as 里 模式_关号 → 地图节点 1..32
TIME_TABLE = [80, 60, 28, 50, 50, 20, 70, 70, 47, 60, 60, 40, 80, 33, 145, 60, 85, 75, 90, 120, 50, 100, 90,
              80, 70, 21, 55, 48, 85, 55, 60, 90]
MODE_NUM = {"adventure": 1, "puzzle": 2, "speed": 3}


def main():
    src = Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
    outdir = Path(sys.argv[2])
    outdir.mkdir(parents=True, exist_ok=True)
    levels = parse(src)
    for lv in levels:
        lv["objects_named"] = [describe(o) for o in lv["objects"]]
        key = f"{MODE_NUM.get(lv['mode'], 0)}_{lv['level']}"
        if key in NODE_ORDER:
            lv["node"] = NODE_ORDER.index(key) + 1
            lv["time_limit"] = TIME_TABLE[lv["node"] - 1]
        lv["size"] = [len(lv["grid"][0]), len(lv["grid"])]
        lv["red_diamonds"] = sum(c == "rd" for r in lv["grid"] for c in r)
        lv["blue_diamonds"] = sum(c == "bd" for r in lv["grid"] for c in r)
    data = {"tile_meaning": TILE_MEANING, "levels": levels}
    (outdir / "forest_levels.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    adv1 = next(l for l in levels if l["mode"] == "adventure" and l["level"] == 1)
    legend = ("图例: # 墙  . 空  ◣◢ 地面斜坡  ◥◤ 天花板斜角  ~ 水池(火人死)  ^ 岩浆池(水人死)  "
              "% 毒池(都死)\n      r 红钻(火人)  b 蓝钻(水人)  1 火人出生  2 水人出生  F 火门  W 水门\n"
              "      L 拉杆  = 拉杆驱动的平台  B 按钮  - 按钮驱动的平台  X 可推箱子(约 2x2 格)\n")
    (outdir / "forest_adventure_01.txt").write_text(legend + "\n" + preview(adv1) + "\n", encoding="utf-8")
    for lv in levels:
        print(lv["mode"], lv["level"], lv["size"], "objects:", len(lv["objects"]),
              "rd/bd:", lv["red_diamonds"], lv["blue_diamonds"])


if __name__ == "__main__":
    main()
