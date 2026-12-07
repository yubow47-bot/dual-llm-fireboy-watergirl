"""验证手感：两人都照现在这样按着不变时，手感预测的结果要和真实跑出来的一模一样。

做法：按录好的通关键表走到某一拍，然后两人各自按住当时的键不放，
  - 手感（影子局面 + 存读档）里算“按住当前键”这一项；
  - 真局面另开一份，同样两人按住不放往后跑 3 秒；
比较两边的文字结果。真局面不开“队友不会死”；手感注明队友会先出事的那几次不比。
用法：python tools/check_foresight.py [关卡=adventure:1]（关卡要有 关卡/solution_<模式>_<关号>.json）
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import foresee  # noqa: E402
import kernel  # noqa: E402

LEVEL = sys.argv[1] if len(sys.argv) > 1 else "adventure:1"
sol = json.load(open(os.path.join(HERE, "关卡", "solution_" + LEVEL.replace(":", "_") + ".json"), encoding="utf-8"))


def life_keys(i):
    return {w: set(sol[w][i]) if i < len(sol[w]) else set() for w in kernel.WHO}


ok = bad = skipped = 0
for start in range(5, min(300, len(sol["fire"])), 7):
    life = [life_keys(i) for i in range(start)]
    real = foresee.fork(LEVEL, life)
    seer = foresee.Seer(LEVEL)
    for k in life:
        seer.follow(k)
    hold = life[-1]
    for who in kernel.WHO:
        o = foresee.OTHER[who]
        menu = seer.menu(real, who, hold[who], False, hold[o], False)
        mine = [r for n, ks, jl, r, now in menu if ks == hold[who] and not jl]
        if not mine:
            continue
        # 真实：另开一份真局面（队友会真死），两人按住不放
        if "真玩到那时" in mine[0]:
            skipped += 1                       # 手感已经注明队友会先出事，真局面那一刻就结束了，不比
            continue
        g = foresee.fork(LEVEL, life)
        truth = foresee._try(g, who, hold[who], hold[o], spare=False)
        if mine[0] == truth:
            ok += 1
        else:
            bad += 1
            print(f"不一致 t={start} {who}: 手感={mine[0]} | 真实={truth}")
print(f"一致 {ok}，不一致 {bad}，队友先出事不比 {skipped}")

# ---------- 宏动作版手感（play.py 现在用的）：菜单里每个动作的预测 = 另开真局面照做的结果 ----------
import macro as mc  # noqa: E402

ok = bad = skipped = 0
for start in range(5, min(300, len(sol["fire"])), 11):
    life = [life_keys(i) for i in range(start)]
    real = foresee.fork(LEVEL, life)
    seer = foresee.Seer(LEVEL)
    for k in life:
        seer.follow(k)
    hold = life[-1]
    for who in kernel.WHO:
        o = foresee.OTHER[who]
        om = (mc.Walk("R") if "R" in hold[o] else mc.Walk("L") if "L" in hold[o] else mc.Wait(None)).start(real.p[o])
        menu, _cant = seer.macro_menu(real, who, None, om)
        hzs = [max(foresee.HORIZON, len(m.plan) + 1) if isinstance(m, mc.GoTo) else foresee.HORIZON
               for _n, m, _s in menu]
        quiet = foresee.still_news(foresee.fork(LEVEL, life), who, om, max([foresee.HORIZON] + hzs), spare=False)
        for (name, m, said), hz in zip(menu, hzs):
            if "真玩到那时" in said:
                skipped += 1
                continue
            g = foresee.fork(LEVEL, life)
            truth = foresee.run_macro(g, who, m, om, spare=False, horizon=hz, quiet=quiet)
            if said == truth:
                ok += 1
            else:
                bad += 1
                print(f"不一致 t={start} {who} {name}: 手感={said} | 真实={truth}")
print(f"宏动作：一致 {ok}，不一致 {bad}，队友先出事不比 {skipped}")
