import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bot import Bot, L, R, J, kernel
b = Bot("adventure:1")
b.run(water=[("wait", 5)])
# 1 底层：火人走过岩浆、跳过水池；水人下台阶、跳过岩浆、走过水池
b.run(fire=[("go", 23.6), ("keys", [[R]] * 2 + [[R, J]] + [[R]] * 5), ("go", 33.0)],
      water=[("go", 15.5), ("keys", [[R]] * 2 + [[R, J]] + [[R]] * 5), ("go", 32.0)])
# 2 右下角：跳上右边的高台，再往左上跳到毒池右边的平台
for w in ("fire", "water"):
    b.run(**{w: [("go", 32.3), ("keys", [[R]] * 2 + [[R, J]] + [[R]] * 3), ("go", 36.8)]})
for w in ("fire", "water"):
    b.run(**{w: [("keys", [[L, J]] + [[L]] * 4), ("go", 30.6)]})
# 3 跳过毒池，上坡，往左撞拉杆（平台1 降下来），跳上平台1
for w in ("fire", "water"):
    b.run(**{w: [("go", 30.4, 0.2), ("keys", [[L]] * 2 + [[L, J]] + [[L]] * 5), ("go", 6.2), ("wait", 6),
                 ("keys", [[L, J]] + [[L]] * 2), ("go", 1.3 if w == "fire" else 2.0)]})
# 4 从平台1 斜跳上左上的地面；水人踩按钮2，火人上平台2 被送上去
g = b.g
up = [("go", 1.1, 0.2), ("keys", [[R], [R, J]] + [[R]] * 3)]
b.run(fire=up + [("go", 32.3), ("until", lambda g: g.platforms[1]["disp"] > 2.95),
                 ("keys", [[R, J]] + [[R]] * 2), ("go", 35.5)],
      water=up + [("go", 10.5, 0.2),
                  ("until", lambda g: g.p["fire"]["x"] > 34 and g.p["fire"]["y"] < 14 and g.p["fire"]["ground"]),
                  ("go", 14.0)])
b.run(fire=[("until", lambda g: g.platforms[1]["disp"] < 0.05), ("keys", [[L, J]] + [[L]] * 2), ("go", 29.5, 0.2)],
      water=[("go", 32.3)])
# 5 火人踩按钮1，水人上平台2；火人离开，水人被送上去
b.run(water=[("until", lambda g: g.platforms[1]["disp"] > 2.95), ("keys", [[R]] * 3 + [[]] + [[R, J]] + [[R]] * 2), ("go", 35.5),
             ("until", lambda g: g.platforms[1]["disp"] < 0.05), ("keys", [[L, J]] + [[L]] * 2), ("go", 30.0)],
      fire=[("until", lambda g: g.p["water"]["x"] > 34 and g.p["water"]["y"] < 14 and g.p["water"]["ground"]),
            ("go", 27.0)])
# 6 火人把箱子往左推下台、推到最左边靠墙；7 两人先后踩箱子上左边高台，再往右跳上土坡，走到各自门口
climb = [("keys", [[L, J], [L], []]), ("wait", 6), ("keys", [[L, J], [L], [L]])]
mound = [("go", 3.4), ("keys", [[R], [R], [R, J]] + [[R]] * 4)]
b.run(fire=[("until", lambda g: g.boxes[0]["body"].position[0] < 6.6, [L]), ("wait", 3)] + climb + mound + [("go", 32.0)],
      water=[("go", 23.0), ("until", lambda g: g.boxes[0]["body"].position[0] < 10.5), ("go", 8.6),
             ("keys", [[L], [L], []])] + climb + [("go", 2.0)] + mound + [("go", 35.0)])
b.run(fire=[("wait", 8)])
print(kernel.render(g))
json.dump(b.script, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "关卡", "solution_adventure_1.json"), "w"))
