"""森林冰火人 —— 无画面内核（按原版数值复刻）。

物理用 Box2D，常数和关卡全部来自原版反编译数据（见 原版数据/PHYSICS.md、原版数据/forest_levels.json）。
确定性：同一台机器上，同样的关卡 + 同样的按键 = 同样的结果。回放里另存了每一步的坐标，渲染不依赖重算。

时间
  1 个物理步 = 原版 1 帧（原版 25 帧/秒，每帧推进 1/26 秒物理时间）
  1 拍 = STEPS_PER_BEAT 个物理步 = 0.2 秒（模型出招的单位）

坐标
  1 格 = 1 个物理单位；格子 (列, 行) 的中心在 (列, 行)；y 向下。角色宽 1 格、高 1.6 格，坐标指身体中心。

目前支持的机关：滑动平台（电梯）、拉杆、按钮、箱子、滑轮、钻石、出口。
球、风、转动平台、吊挂平台还没做，用到它们的关卡 load 时会报错。
"""
import json
import math
import os

from Box2D import b2World, b2PolygonShape, b2_dynamicBody, b2PulleyJointDef, b2RopeJointDef

HERE = os.path.dirname(os.path.abspath(__file__))
LEVELS_JSON = os.path.join(HERE, "原版数据", "forest_levels.json")

WHO = ("fire", "water")
KEY = {"左": "L", "右": "R", "跳": "J", "等": "", "重来": "P"}   # P：原版按 P 暂停，菜单里点“重来”
STEPS_PER_BEAT = 5
MAX_SEG_TICKS = 30          # 一段最多 30 拍 = 6 秒
FPS = 25.0                  # 原版帧率：计时按真实时间，1 步 = 1/25 秒
DT = 1 / 26                 # 原版每帧推进的物理时间
GRAVITY = 26.0
MOVE_FORCE, MAX_SPEED, JUMP_SPEED = 17.0, 7.0, 13.5
PLATFORM_SPEED = 2.0
DOOR_FRAMES = 22            # 站在门前这么多步，门才完全打开

POOL = {"5": "water", "51": "water", "52": "water", "6": "fire", "61": "fire", "62": "fire",
        "7": "black", "71": "black", "72": "black"}
KILLS = {"fire": ("water", "black"), "water": ("fire", "black")}
POOL_NAME = {"water": "水池", "fire": "岩浆", "black": "毒池"}
TILE_CHAR = {"0": ".", "1": "#", "-1": "◣", "-2": "◢", "-3": "◥", "-4": "◤",
             "5": "~", "51": "~", "52": "~", "6": "^", "61": "^", "62": "^",
             "7": "%", "71": "%", "72": "%", "bd": ".", "rd": ".", "gr": "."}
SUPPORTED = {"exits", "slide_platform", "lever", "button", "box", "CreatePulley"}
MIN_PULLEY = 2.0             # 原版 Box2D 2.0 的 b2_minPulleyLength：滑轮哪一边的绳子都不会短过 2 格
GROUND_GROUP, CHAR_GROUP = -8, -4   # 原版的碰撞分组：同组互不碰撞


def _cell(v):
    return int(math.floor(v + 0.5))


class Game:
    def __init__(self, level):
        self.level = level
        self.grid = level["grid"]
        self.h, self.w = len(self.grid), len(self.grid[0])
        self.t = 0                  # 已过的拍数
        self.steps = 0              # 已过的物理步数
        self.over = None            # None / "win" / "death"
        self.world = b2World(gravity=(0, GRAVITY), doSleep=True)
        self._build_ground()
        self.gems = {"fire": 0, "water": 0}
        self.platforms, self.levers, self.buttons, self.boxes, self.pulleys = [], [], [], [], []
        self._build_objects()
        self.chars = {}
        for who in WHO:
            self.chars[who] = self._make_char(who, level["start_" + who])
        self.p = {}
        self._publish()

    # ---------- 建关 ----------
    def _build_ground(self):
        g = self.ground = self.world.CreateStaticBody()
        g.userData = {"kind": "ground"}
        kw = dict(density=0, friction=0.3, restitution=0, groupIndex=GROUND_GROUP)
        # 实心墙：先按行合并成横条，再把上下相同的横条合并成矩形，减少接缝
        runs = {}
        for r, row in enumerate(self.grid):
            c = 0
            while c < self.w:
                if row[c] == "1":
                    c0 = c
                    while c < self.w and row[c] == "1":
                        c += 1
                    runs.setdefault((c0, c - 1), []).append(r)
                else:
                    c += 1
        for (c0, c1), rows in runs.items():
            start = prev = rows[0]
            for r in rows[1:] + [None]:
                if r is not None and r == prev + 1:
                    prev = r
                    continue
                g.CreatePolygonFixture(box=((c1 - c0 + 1) / 2, (prev - start + 1) / 2,
                                            ((c0 + c1) / 2, (start + prev) / 2), 0), **kw)
                if r is not None:
                    start = prev = r
        self.gem_fix = []
        for r, row in enumerate(self.grid):
            for c, t in enumerate(row):
                tri = None
                if t == "-1":
                    tri = [(c - .5, r + .5), (c - .5, r - .5), (c + .5, r + .5)]
                elif t == "-2":
                    tri = [(c - .5, r + .5), (c + .5, r - .5), (c + .5, r + .5)]
                elif t == "-3":
                    tri = [(c - .5, r - .5), (c + .5, r - .5), (c + .5, r + .5)]
                elif t == "-4":
                    tri = [(c - .5, r - .5), (c + .5, r - .5), (c - .5, r + .5)]
                if tri:
                    g.CreatePolygonFixture(shape=b2PolygonShape(vertices=tri),
                                           **{**kw, "friction": 1.0 if t == "-4" else 0.3})
                elif t in POOL:
                    liquid = POOL[t]
                    if t in ("5", "6", "7"):      # 池中段：上半格是液体，下半格是池底
                        g.CreatePolygonFixture(box=(.5, .25, (c, r - .25), 0), isSensor=True,
                                               userData={"pool": liquid})
                    else:                         # 池边：液面更低，外侧有一小段斜坡
                        g.CreatePolygonFixture(box=(.5, .5, (c, r + .25), 0), isSensor=True,
                                               userData={"pool": liquid})
                        left = t.endswith("1")
                        tri = ([(c - .5, r), (c - .5, r - .5), (c + .5, r)] if left else
                               [(c - .5, r), (c + .5, r - .5), (c + .5, r)])
                        g.CreatePolygonFixture(shape=b2PolygonShape(vertices=tri), **kw)
                    g.CreatePolygonFixture(box=(.5, .25, (c, r + .25), 0), **kw)
                elif t in ("rd", "bd"):
                    f = g.CreatePolygonFixture(box=(.5, .5, (c, r), 0), isSensor=True,
                                               userData={"gem": "fire" if t == "rd" else "water", "pos": (c, r)})
                    self.gem_fix.append(f)

    def _build_objects(self):
        objs = self.level["objects_named"]
        bad = sorted({o["kind"] for o in objs} - SUPPORTED)
        if bad:
            raise NotImplementedError(f"这一关用到了还没实现的机关：{bad}")
        lever_plats, button_plats = [], []      # 原版按创建顺序把平台和驱动一一配对
        for o in objs:
            k = o["kind"]
            if k == "exits":
                self.doors = {}
                for who, key in (("fire", "fire_door"), ("water", "water_door")):
                    x, y = o[key]
                    b = self.world.CreateStaticBody(position=(x, y + 0.86))
                    b.CreatePolygonFixture(box=(1.0, 0.25), isSensor=True, userData={"door": who})
                    self.doors[who] = {"x": x, "y": y, "frame": 1, "at": False, "body": b}
            elif k == "slide_platform":
                x, y = o["center"]
                b = self.world.CreateKinematicBody(position=(x, y))
                b.CreatePolygonFixture(box=(o["half_width"], o["half_height"]), friction=0.3,
                                       groupIndex=GROUND_GROUP)
                b.userData = {"kind": "platform"}
                p = {"body": b, "home": (x, y), "axis": tuple(o["axis"]), "travel": o["travel"],
                     "hw": o["half_width"], "hh": o["half_height"], "on": False, "disp": 0.0,
                     "driver": "lever" if o["driver"] == "lever" else "button"}
                if not isinstance(p["travel"], (int, float)):
                    raise NotImplementedError("平台行程不是从原位出发的，还没处理")
                self.platforms.append(p)
                (lever_plats if p["driver"] == "lever" else button_plats).extend(
                    [p] * (1 + int(o["extra_links"])))
            elif k == "lever":
                x, y = o["pos"]
                b = self.world.CreateStaticBody(position=(x, y))
                b.CreatePolygonFixture(box=(0.4, 0.75), isSensor=True, userData={"lever": True})
                self.levers.append({"x": x, "y": y, "body": b,
                                    "lean": 1 if o["initial_lean"] == "right" else -1,
                                    "on_lean": 1 if o["on_when_lean"] == "right" else -1})
            elif k == "button":
                x, y = o["pos"]
                b = self.world.CreateStaticBody(position=(x, y + 0.35))
                b.CreatePolygonFixture(box=(0.5, 0.15), isSensor=True, userData={"button": True})
                self.buttons.append({"x": x, "y": y, "body": b, "down": False})
            elif k == "box":
                x, y = o["center"]
                b = self.world.CreateDynamicBody(position=(x, y), linearDamping=2, angularDamping=2,
                                                 allowSleep=False)
                b.CreatePolygonFixture(box=tuple(o["half_size"]), density=0.3, friction=0.05, restitution=0)
                b.userData = {"kind": "box"}
                self.boxes.append({"body": b, "half": o["half_size"][0]})
            elif k == "CreatePulley":
                # 原版 level.as CreatePulley：两块挂在绳上的平台（会动的刚体，不转），绳子绕过顶上两个滑轮，
                # 一边往下另一边就往上（ratio 1）。第二块平台的宽照原版取第一块的（原版就是这么写的）。
                ga, gb, sa, sb, pa, pb = o["args"][:6]
                pair = []
                for pos, anc, (hw, hh) in ((pa, ga, (sa[1], sa[0])), (pb, gb, (sa[1], sb[0]))):
                    b = self.world.CreateDynamicBody(position=tuple(pos), fixedRotation=True, allowSleep=False)
                    b.CreatePolygonFixture(box=(hw, hh), density=0.7, friction=0.1)
                    b.userData = {"kind": "pulley"}
                    pair.append({"body": b, "hw": hw, "hh": hh, "anchor": tuple(anc)})
                total = math.dist(pa, ga) + math.dist(pb, gb)
                d = b2PulleyJointDef()
                d.bodyA, d.bodyB = pair[0]["body"], pair[1]["body"]
                d.groundAnchorA, d.groundAnchorB = tuple(ga), tuple(gb)
                d.localAnchorA, d.localAnchorB = (0, 0), (0, 0)
                d.ratio, d.collideConnected = 1.0, True
                self.pulleys.append({"sides": pair, "total": total, "def": d, "joint": None, "ropes": [None, None]})
        for lv, p in zip(self.levers, lever_plats):
            lv["platform"] = p
        for bt, p in zip(self.buttons, button_plats):
            bt["platform"] = p

    def _pulley_joints(self, pl, ropes=False):
        """滑轮的关节。主关节（滑轮本身）每一步现拆现建：它一直吊着平台、攒着冲量，冲量存不了档，每步从零建起，
        真局面和影子局面就只差在刚体上。绳长总和固定为建关时的值（不按当下位置重算，不然误差会一步步攒下来）。
        原版 Box2D 2.0 的滑轮自带“每边绳子不短于 2 格”，2.3 没有了，用两根最长 总长-2 的绳子补上。
        这两根绳子松着时不攒冲量（引擎每步清零），只在绷紧时、读档后（ropes=True）重建，省掉大半的拆建。"""
        a, b = pl["sides"]
        if pl["joint"] is not None:
            self.world.DestroyJoint(pl["joint"])
        d = pl["def"]
        la = math.dist(tuple(a["body"].worldCenter), a["anchor"])
        d.lengthA, d.lengthB = la, pl["total"] - la
        pl["joint"] = self.world.CreateJoint(d)
        for k, side in enumerate((a, b)):
            r = pl["ropes"][k]
            if r is not None and not ropes and r.limitState == 0:
                continue
            if r is not None:
                self.world.DestroyJoint(r)
            rd = b2RopeJointDef()
            rd.bodyA, rd.bodyB = side["body"], self.ground
            rd.localAnchorA, rd.localAnchorB = (0, 0), side["anchor"]
            rd.maxLength = pl["total"] - MIN_PULLEY
            rd.collideConnected = True
            pl["ropes"][k] = self.world.CreateJoint(rd)

    def _make_char(self, who, pos):
        b = self.world.CreateDynamicBody(position=tuple(pos), fixedRotation=True, allowSleep=False)
        b.userData = {"kind": "char", "who": who}
        b.CreateCircleFixture(radius=0.5, pos=(0, -0.3), density=0.6, friction=0, restitution=0.1,
                              groupIndex=CHAR_GROUP)
        b.CreateCircleFixture(radius=0.3, pos=(0, 0.5), density=0.01, friction=0.2, restitution=0.1,
                              groupIndex=CHAR_GROUP, userData={"legs": who})
        b.CreatePolygonFixture(shape=b2PolygonShape(vertices=[(-.5, -.3), (.5, -.3), (.3, .5), (-.3, .5)]),
                               density=0.5, friction=0, groupIndex=CHAR_GROUP)
        return {"body": b, "alive": True, "jump_held": False, "ground": False, "feet": (0.0, 0.0)}

    # ---------- 每个物理步 ----------
    def _touching(self, body):
        """这个刚体当前所有真正接触着的 (我方夹具, 对方夹具, 从对方指向我方的法线)。"""
        out = []
        for ce in body.contacts:
            c = ce.contact
            if not c.touching:
                continue
            fa, fb = c.fixtureA, c.fixtureB
            wm = c.worldManifold            # 必须先留住这个对象再取法线
            n = (wm.normal[0], wm.normal[1])
            if fa.body == body:
                out.append((fa, fb, (-n[0], -n[1])))
            else:
                out.append((fb, fa, (n[0], n[1])))
        return out

    def _feet(self, who):
        """脚下最“朝上”的接触法线。每个物理步走完就记下来，下一步操控时用（原版就是读上一步留下的接触）。
        记下来而不是下一步现读：读档后引擎里的接触重算不出和真局面一模一样的（真局面里有的接触是步中途更新的），
        第 1 关 324 拍里有 16 拍读档后脚下接触对不上，影子里就“没跳起来”。"""
        nx = ny = 0.0
        for mine, other, n in self._touching(self.chars[who]["body"]):
            if other.sensor or not (mine.userData and "legs" in mine.userData):
                continue
            if n[1] < ny:
                nx, ny = n
        return nx, ny

    def _control(self, who, keys):
        """原版 level.as Update() 里的人物操控，逐条照搬。"""
        ch = self.chars[who]
        b = ch["body"]
        nx, ny = ch["feet"]                 # 脚下最“朝上”的接触法线（上一步走完时记下的，见 _feet）
        ch["ground"] = ny < -0.2
        vx = b.linearVelocity[0]
        right, left = "R" in keys, "L" in keys
        if right and left:
            left = False                    # 原版先判右键
        if (right and vx < MAX_SPEED) or (left and vx > -MAX_SPEED):
            s = 1 if right else -1
            if nx == 0 and ny == 0:
                fx, fy = s * MOVE_FORCE, 0.0
            else:
                fx, fy = -ny * MOVE_FORCE * s, nx * MOVE_FORCE * s
                if -14 < fy < -0.5:
                    fx += 12 * s            # 上坡助力（原版阈值是 0；这里留 0.5 的余量，
                                            # 免得平地上法线的浮点噪声随机触发助力）
                if fy < -14:
                    fy = 0.0                # 不能贴墙往上爬
            if vx * s < 0:
                fx *= 3                     # 反向时刹得更快
            b.ApplyForce((fx, fy), b.worldCenter, True)
        if not right and not left and vx != 0:
            b.ApplyForce((-vx * 7, 0), b.worldCenter, True)
        if "J" in keys:
            if not ch["jump_held"] and ch["ground"]:
                b.linearVelocity = (b.linearVelocity[0], -JUMP_SPEED)
            ch["jump_held"] = True          # 必须松开再按才能再跳
        else:
            ch["jump_held"] = False

    def _physics_step(self, keys):
        ev = []
        for who in WHO:
            if self.chars[who]["alive"]:
                self._control(who, keys.get(who, set()))
        for p in self.platforms:
            target = p["travel"] if p["on"] else 0.0
            v = max(-PLATFORM_SPEED, min(PLATFORM_SPEED, (target - p["disp"]) / DT))
            p["body"].linearVelocity = (p["axis"][0] * v, p["axis"][1] * v)
        for pl in self.pulleys:
            self._pulley_joints(pl)
        if getattr(self, "keep_pre", False):      # 预判用：记下这一步之前的位置（引擎的接触信息基于它）
            self.pre = [(b, tuple(b.position), b.angle) for b in self.world.bodies]
        self.world.Step(DT, 10, 10)
        self.world.ClearForces()
        self.steps += 1
        for who in WHO:
            self.chars[who]["feet"] = self._feet(who)
        for p in self.platforms:
            pos = p["body"].position
            p["disp"] = (pos[0] - p["home"][0]) * p["axis"][0] + (pos[1] - p["home"][1]) * p["axis"][1]
        # 拉杆：被人或箱子带着横向速度撞过去，就倒向那一边
        for i, lv in enumerate(self.levers):
            for _, other, _n in self._touching(lv["body"]):
                if other.sensor or other.body.type != b2_dynamicBody:
                    continue
                vx = other.body.linearVelocity[0]
                lean = 1 if vx > 0.5 else -1 if vx < -0.5 else lv["lean"]
                if lean != lv["lean"]:
                    lv["lean"] = lean
                    on = lean == lv["on_lean"]
                    who = (other.body.userData or {}).get("who", "box")
                    lv["by"] = who               # 最近一次是谁碰倒的（只是记录，不影响物理）
                    ev.append({"type": "lever", "id": i, "on": on, "who": who})
            if "platform" in lv:
                lv["platform"]["on"] = lv["lean"] == lv["on_lean"]
        # 按钮：有人或箱子压着才算按下；同一个平台的多个按钮，任一按下就算
        pressed = {}
        for i, bt in enumerate(self.buttons):
            down = any(not o.sensor and o.body.type == b2_dynamicBody
                       for _, o, _n in self._touching(bt["body"]))
            if down != bt["down"]:
                bt["down"] = down
                ev.append({"type": "button", "id": i, "down": down})
            if "platform" in bt:
                key = id(bt["platform"])
                pressed[key] = (bt["platform"], pressed.get(key, (None, False))[1] or down)
        for p, down in pressed.values():
            p["on"] = down
        # 人物：死亡、钻石、门
        for who in WHO:
            ch = self.chars[who]
            if not ch["alive"]:
                continue
            at_door = False
            for mine, other, _n in self._touching(ch["body"]):
                ud = other.userData or {}
                legs = bool(mine.userData and "legs" in mine.userData)
                if legs and ud.get("pool") in KILLS[who]:
                    if who in getattr(self, "spare", ()):   # 预判试跑：只记下她会出事，不结束这一局
                        # 只记一次，然后她不再参与物理（真局面在这一刻就结束了，她不该再推箱子、压按钮）
                        ev.append({"type": "spared", "who": who, "by": POOL_NAME[ud["pool"]]})
                        ch["body"].active = False
                        break
                    ch["alive"] = False
                    ev.append({"type": "death", "who": who, "by": POOL_NAME[ud["pool"]]})
                if ud.get("gem") == who and other in self.gem_fix:
                    self.gem_fix.remove(other)
                    if not getattr(self, "dry", False):     # 预判试跑时不真销毁，跑完要读档
                        self.ground.DestroyFixture(other)
                    self.gems[who] += 1
                    ev.append({"type": "gem", "who": who, "pos": list(ud["pos"])})
                if legs and ud.get("door") == who:
                    at_door = True
            d = self.doors[who]
            d["at"] = at_door
            d["frame"] = min(DOOR_FRAMES, d["frame"] + 1) if at_door else max(1, d["frame"] - 1)
        if any(e["type"] == "death" for e in ev):
            self.over = "death"
        elif all(self.doors[w]["at"] and self.doors[w]["frame"] >= DOOR_FRAMES for w in WHO):
            self.over = "win"
            ev.append({"type": "win", **self.result()})
        return ev

    # ---------- 对外 ----------
    def hanging(self):
        """所有吊在滑轮上的平台（一个滑轮两块）：[(滑轮序号, 这一块, 另一块)]。"""
        return [(i, s, pl["sides"][1 - j]) for i, pl in enumerate(self.pulleys) for j, s in enumerate(pl["sides"])]

    def seconds(self):
        return self.steps / FPS

    def gems_total(self):
        return {"fire": self.level["red_diamonds"], "water": self.level["blue_diamonds"]}

    def result(self):
        """原版评级：限时内 +1，钻石全收 +1；2 分 A，1 分 B，0 分 C。"""
        tot, limit = self.gems_total(), self.level.get("time_limit")
        in_time = limit is None or int(self.seconds()) <= limit
        all_gems = all(self.gems[w] == tot[w] for w in WHO)
        return {"seconds": round(self.seconds(), 1), "time_limit": limit, "in_time": in_time,
                "gems": dict(self.gems), "gems_total": tot, "grade": "CBA"[in_time + all_gems]}

    def frame(self):
        """当前这一步的全部可动物体，回放和渲染用。"""
        f = {}
        for who in WHO:
            b = self.chars[who]["body"]
            f[who] = [round(b.position[0], 3), round(b.position[1], 3)]
        if self.platforms:
            f["plat"] = [[round(p["body"].position[0], 3), round(p["body"].position[1], 3)]
                         for p in self.platforms]
        if self.boxes:
            f["box"] = [[round(x["body"].position[0], 3), round(x["body"].position[1], 3),
                         round(x["body"].angle, 3)] for x in self.boxes]
        if self.pulleys:
            f["pulley"] = [[round(s["body"].position[0], 3), round(s["body"].position[1], 3)]
                           for pl in self.pulleys for s in pl["sides"]]
        return f

    def _publish(self):
        for who in WHO:
            ch = self.chars[who]
            b = ch["body"]
            self.p[who] = {"x": round(b.position[0], 2), "y": round(b.position[1], 2),
                           "vx": round(b.linearVelocity[0], 1), "vy": round(b.linearVelocity[1], 1),
                           "ground": ch["ground"], "alive": ch["alive"]}

    # ---------- 存档 / 读档（手感、找路的影子局面用） ----------
    # 局面的全部状态都在这里存、在这里读：引擎里的刚体和接触，加上上面 Python 这边记着的东西。
    # 往 Game 里加了新状态，就要在这两处一起加（不然影子读档后和真局面对不上，第 22 局的接触冲量就是这么漏的）。
    def snapshot(self):
        bodies = [(b, tuple(b.position), b.angle, tuple(b.linearVelocity), b.angularVelocity, b.awake)
                  for b in self.world.bodies]
        py = {"chars": {w: {k: self.chars[w][k] for k in ("alive", "jump_held", "ground", "feet")} for w in WHO},
              "plats": [(p["on"], p["disp"]) for p in self.platforms],
              "levers": [lv["lean"] for lv in self.levers],
              "lever_by": [lv.get("by") for lv in self.levers],
              "buttons": [bt["down"] for bt in self.buttons],
              "doors": {w: (self.doors[w]["at"], self.doors[w]["frame"]) for w in WHO},
              "gems": dict(self.gems), "gem_fix": list(self.gem_fix),
              "t": self.t, "steps": self.steps, "over": self.over}
        return bodies, py, list(getattr(self, "pre", [])), self._impulses()

    @staticmethod
    def _ckey(c):
        return int(c.fixtureA.this), int(c.fixtureB.this), c.childIndexA, c.childIndexB

    def _impulses(self):
        """接触点上攒着的冲量（引擎下一步拿它热启动）。不存的话，推演里试过的分支（比如被平台压着的）会在接触上
        留下很大的冲量，读档后影子和真局面不一样：真局面冲量约 0.8，试过一轮找路后读回来是约 90，影子里的人被一股
        假摩擦钉住，手感就说错了。"""
        return {self._ckey(c): [(pt.normalImpulse, pt.tangentImpulse) for pt in c.manifold.points]
                for c in self.world.contacts}

    def restore(self, snap):
        """读档。要先开 keep_pre（存档时记下了“上一步之前”的位置）。"""
        bodies, py, pre, imp = snap
        # 先摆回“上一步之前”的位置，让引擎按它重算接触（和真局面一样滞后一步），再摆回现在的位置
        for b, pos, ang in pre:
            b.transform = (pos, ang)
        self.world.Step(0, 8, 3)          # 时长为 0：不动任何东西，只重算“谁碰着谁”
        self.world.ClearForces()
        for c in self.world.contacts:      # 接触点的冲量也读回存档时的样子；存档里没有的接触清零
            saved = imp.get(self._ckey(c), ())
            for j, pt in enumerate(c.manifold.points):
                pt.normalImpulse, pt.tangentImpulse = saved[j] if j < len(saved) else (0.0, 0.0)
        for b, pos, ang, lv, av, awake in bodies:
            b.active = True                # 推演里出事的队友会被停掉，读档时恢复
            b.transform = (pos, ang)
            b.linearVelocity = lv
            b.angularVelocity = av
            b.awake = awake
        for w in WHO:
            self.chars[w].update(py["chars"][w])
        for p, (on, disp) in zip(self.platforms, py["plats"]):
            p["on"], p["disp"] = on, disp
        for lv, lean in zip(self.levers, py["levers"]):
            lv["lean"] = lean
        for lv, by in zip(self.levers, py.get("lever_by") or [None] * len(self.levers)):
            lv["by"] = by
        for bt, down in zip(self.buttons, py["buttons"]):
            bt["down"] = down
        for w in WHO:
            self.doors[w]["at"], self.doors[w]["frame"] = py["doors"][w]
        self.gems = dict(py["gems"])
        self.gem_fix = list(py["gem_fix"])
        self.t, self.steps, self.over = py["t"], py["steps"], py["over"]
        self.pre = pre
        for pl in self.pulleys:            # 滑轮的绳子可能在试过的分支里绷紧过：照读回来的样子重建
            self._pulley_joints(pl, ropes=True)
        self._publish()

    def tick_frame(self, keys):
        """只走一帧（原版 25 帧/秒，一帧 = 1/26 秒物理）。

        beat() 是 5 帧一拍（0.2 秒），给调度器按拍推进用；实时自己玩要一帧一帧走，
        不然 25 拍/秒就是 5 倍速。keys 同 beat。"""
        ev = []
        if self.over:
            return ev
        for e in self._physics_step(keys):
            ev.append({"t": self.t, **e})
        for who in WHO:
            ch = self.chars[who]
            ch["ground"] = any(n[1] < -0.2 and not o.sensor and m.userData and "legs" in m.userData
                               for m, o, n in self._touching(ch["body"]))
        self._publish()
        return ev

    def beat(self, keys, frames=None):
        """前进一拍。keys = {"fire": set, "water": set}，元素取自 L R J。返回事件列表。"""
        ev = []
        self.t += 1
        for _ in range(STEPS_PER_BEAT):
            if self.over:
                break
            for e in self._physics_step(keys):
                ev.append({"t": self.t, **e})
            if frames is not None:
                frames.append(self.frame())
        # 刷新“是否着地”
        for who in WHO:
            ch = self.chars[who]
            ch["ground"] = any(n[1] < -0.2 and not o.sensor and m.userData and "legs" in m.userData
                               for m, o, n in self._touching(ch["body"]))
        self._publish()
        return ev


# ---------- 给调度器用的函数接口 ----------
def load(spec="adventure:1"):
    """spec 形如 "adventure:1"（模式:关号）。模式有 adventure / puzzle / speed。"""
    mode, _, num = str(spec).partition(":")
    data = json.load(open(LEVELS_JSON, encoding="utf-8"))
    for lv in data["levels"]:
        if lv["mode"] == mode and lv["level"] == int(num or 1):
            return Game(lv)
    raise ValueError(f"找不到关卡 {spec}")


def step(st, keys):
    return st.beat(keys)


def expand(plan):
    """[["右+跳", 1], ["右", 3]] -> 每拍一个按键集合。不认识的键忽略，时长夹在 1..10 拍。"""
    out = []
    for item in plan or []:
        try:
            name, n = item[0], int(item[1])
        except Exception:
            continue
        ks = {KEY[s] for s in str(name).split("+") if s in KEY} - {""}
        if "P" in ks:                 # 重来是一次性的动作，按到就结束本段
            out.append({"P"})
            break
        out += [ks] * max(1, min(10, n))
    return out[:MAX_SEG_TICKS] or [set()]


STOP_EVENTS = ("death", "win", "lever", "button", "retry")


def run_segment(st, plans, replay):
    """两人同时出招。跑到两人都按完、或出事（死亡/过关/机关变化/有人按重来）为止。
    先按完的一方松手等着，不会截断队友还没执行的按键。
    有人按“重来”：这一拍不再前进，返回 retry 事件，由调度器把关卡复原（和原版一样，另一人没有否决权）。"""
    seq = {w: expand(plans.get(w)) for w in WHO}
    events = []
    for i in range(max(len(seq["fire"]), len(seq["water"]))):
        keys = {w: (seq[w][i] if i < len(seq[w]) else set()) for w in WHO}
        who_p = [w for w in WHO if "P" in keys[w]]
        if who_p:
            ev = [{"t": st.t, "type": "retry", "who": who_p[0] if len(who_p) == 1 else "both",
                   "seconds": round(st.seconds(), 1)}]
            replay.append({"t": st.t, "fire": sorted(keys["fire"]), "water": sorted(keys["water"]),
                           "pos": {w: [st.p[w]["x"], st.p[w]["y"]] for w in WHO}, "frames": [], "ev": ev})
            events += ev
            break
        frames = []
        ev = st.beat(keys, frames)
        replay.append({"t": st.t, "fire": sorted(keys["fire"]), "water": sorted(keys["water"]),
                       "pos": {w: [st.p[w]["x"], st.p[w]["y"]] for w in WHO},
                       "frames": frames, "ev": ev})
        events += ev
        if any(e["type"] in STOP_EVENTS for e in ev):
            break
    return events


def render(st):
    """给两个 AI 看的局面：同一份字符地图 + 精确数值。"""
    g = [[TILE_CHAR.get(c, "?") for c in row] for row in st.grid]

    def put(x, y, ch):
        c, r = _cell(x), _cell(y)
        if 0 <= r < st.h and 0 <= c < st.w:
            g[r][c] = ch

    for f in st.gem_fix:
        ud = f.userData
        put(ud["pos"][0], ud["pos"][1], "r" if ud["gem"] == "fire" else "b")
    for who, ch in (("fire", "F"), ("water", "W")):
        d = st.doors[who]
        put(d["x"], d["y"] + 0.5, ch)
    for lv in st.levers:
        put(lv["x"], lv["y"], "L")
    for bt in st.buttons:
        put(bt["x"], bt["y"], "B")
    for p in st.platforms:
        x, y = p["body"].position
        cx = x - p["hw"] + 0.5
        while cx < x + p["hw"]:
            put(cx, y, "=")
            cx += 1
    for pl in st.pulleys:
        for s in pl["sides"]:
            x, y = s["body"].position
            cx = x - s["hw"] + 0.5
            while cx < x + s["hw"]:
                put(cx, y, "=")
                cx += 1
    for bx in st.boxes:                 # 箱子画在它覆盖了大半的格子上，不盖住墙
        x, y, h = bx["body"].position[0], bx["body"].position[1], bx["half"]
        for r in range(_cell(y - h), _cell(y + h) + 1):
            for c in range(_cell(x - h), _cell(x + h) + 1):
                ov = (max(0, min(c + .5, x + h) - max(c - .5, x - h)) *
                      max(0, min(r + .5, y + h) - max(r - .5, y - h)))
                if ov >= 0.4 and 0 <= r < st.h and 0 <= c < st.w and g[r][c] != "#":
                    g[r][c] = "X"
    for who, ch in (("fire", "f"), ("water", "w")):
        if st.p[who]["alive"]:
            put(st.p[who]["x"], st.p[who]["y"], ch)

    tens = "".join(str(i // 10) if i % 10 == 0 else " " for i in range(st.w))
    ones = "".join(str(i % 10) for i in range(st.w))
    out = [f"     {tens}", f"列号 {ones}"]
    out += [f"行{r:>2} " + "".join(row) for r, row in enumerate(g)]

    def who_line(name, who):
        p = st.p[who]
        state = "站在地上" if p["ground"] else "在空中"
        return (f"{name}：列 {p['x']:.1f}，行 {p['y']:.1f}；速度 横 {p['vx']:+.1f} 纵 {p['vy']:+.1f} 格/秒"
                f"（纵向正数是往下）；{state}")

    out.append(who_line("火人 f", "fire"))
    out.append(who_line("水人 w", "water"))
    for i, lv in enumerate(st.levers):
        out.append(f"拉杆{i + 1}（列 {lv['x']:g} 行 {lv['y']:g}）：现在倒向{'右' if lv['lean'] > 0 else '左'}，"
                   f"{'开' if lv['lean'] == lv['on_lean'] else '关'}着；"
                   f"往{'右' if lv['on_lean'] > 0 else '左'}推是开")
    for i, bt in enumerate(st.buttons):
        out.append(f"按钮{i + 1}（列 {bt['x']:g} 行 {bt['y']:g}）：{'被压着' if bt['down'] else '没人压'}")
    for i, p in enumerate(st.platforms):
        x, y = p["body"].position
        tx, ty = p["home"][0] + p["axis"][0] * p["travel"], p["home"][1] + p["axis"][1] * p["travel"]
        drv = "拉杆" if p["driver"] == "lever" else "按钮"
        moving = abs(p["disp"] - (p["travel"] if p["on"] else 0)) > 0.01
        out.append(f"平台{i + 1}（{drv}控制，宽 {2 * p['hw']:g} 格）：中心在 列 {x:.1f} 行 {y:.1f}；"
                   f"{drv}关时停在 行 {p['home'][1]:g}，开时停在 列 {tx:g} 行 {ty:g}；"
                   f"{'正在移动' if moving else '停着'}")
    for i, pl in enumerate(st.pulleys):
        (xa, ya), (xb, yb) = (s["body"].position for s in pl["sides"])
        out.append(f"滑轮{i + 1}：两块平台用一根绳子连着，一块往下另一块就往上；"
                   f"一块在 列 {xa:.1f} 行 {ya:.1f}，另一块在 列 {xb:.1f} 行 {yb:.1f}")
    for bx in st.boxes:
        x, y = bx["body"].position
        out.append(f"箱子 X（约 2×2 格，可以推、可以踩）：中心在 列 {x:.1f} 行 {y:.1f}")
    tot = st.gems_total()
    out.append(f"钻石：火人 {st.gems['fire']}/{tot['fire']}，水人 {st.gems['water']}/{tot['water']}")
    for who, name in (("fire", "火门 F"), ("water", "水门 W")):
        d = st.doors[who]
        out.append(f"{name}（列 {d['x']:g}）：{'本人正站在门前' if d['at'] else '没人'}")
    limit = st.level.get("time_limit")
    out.append(f"已过 {st.t} 拍（{st.seconds():.1f} 秒）" + (f"；评级限时 {limit} 秒" if limit else ""))
    return "\n".join(out)
