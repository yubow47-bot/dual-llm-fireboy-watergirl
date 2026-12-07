"""闭环小机器人：用“走到某列 / 按一串键 / 等到某条件”拼出通关路线，并把逐拍按键录下来。
录下的按键表是开环的，之后原样重放即可（内核是确定性的）。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import kernel

L, R, J = "L", "R", "J"


class Bot:
    def __init__(self, spec):
        self.g = kernel.load(spec)
        self.script = {w: [] for w in kernel.WHO}
        self.events = []

    def _keys(self, who, cmd):
        """返回 (这一拍的按键, 命令是否结束)。"""
        g, p = self.g, self.g.p[who]
        kind = cmd[0]
        if kind == "go":
            x, tol = cmd[1], max(0.65, cmd[2] if len(cmd) > 2 else 0.65)   # 一拍轻点约走 1.2 格，再细会来回摆
            d = x - p["x"]
            if abs(d) <= tol and abs(p["vx"]) < 1.0:
                return set(), True
            key = R if d > 0 else L
            if abs(d) > 2.2:
                return {key}, False
            if abs(d) > tol and abs(p["vx"]) < 1.5:
                return {key}, False
            return set(), False
        if kind == "keys":
            if not cmd[1]:
                return set(), True
            return set(cmd[1].pop(0)), not cmd[1]
        if kind == "wait":
            cmd[1] -= 1
            return set(), cmd[1] <= 0
        if kind == "until":
            hold = set(cmd[2]) if len(cmd) > 2 else set()
            if cmd[1](g):
                return set(), True
            return hold, False
        raise ValueError(kind)

    def run(self, fire=(), water=(), limit=400, verbose=True):
        q = {"fire": [list(c) for c in fire], "water": [list(c) for c in water]}
        for c in q["fire"] + q["water"]:
            if c[0] == "keys":
                c[1] = [set(k) for k in c[1]]
        n = 0
        while (q["fire"] or q["water"]) and not self.g.over and n < limit:
            keys = {}
            for w in kernel.WHO:
                keys[w] = set()
                while q[w]:
                    k, done = self._keys(w, q[w][0])
                    if done:
                        q[w].pop(0)
                    if k or not done or not q[w]:
                        keys[w] = k
                        break
            ev = self.g.beat(keys)
            for w in kernel.WHO:
                self.script[w].append(sorted(keys[w]))
            self.events += ev
            if verbose and ev:
                print("  ", ev)
            n += 1
        if verbose:
            g = self.g
            print(f"t={g.t} ({g.seconds():.1f}s) fire=({g.p['fire']['x']},{g.p['fire']['y']},g={g.p['fire']['ground']}) "
                  f"water=({g.p['water']['x']},{g.p['water']['y']},g={g.p['water']['ground']}) "
                  f"gems={g.gems} over={g.over}" + ("  [超时未完成]" if n >= limit else ""))
