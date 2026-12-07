"""内核自测：能通关、确定性、会死、机关、评级。python test_kernel.py"""
import json, os
import kernel

HERE = os.path.dirname(os.path.abspath(__file__))
SOL = json.load(open(os.path.join(HERE, "关卡", "solution_adventure_1.json")))


def play(script, n=None):
    st, log, frames = kernel.load("adventure:1"), [], []
    for i in range(n or len(script["fire"])):
        keys = {w: set(script[w][i]) if i < len(script[w]) else set() for w in kernel.WHO}
        log += st.beat(keys, frames)
        if st.over:
            break
    return st, log, frames


# 1. 已知解法能通关，钻石全收，评级 A
st, log, frames = play(SOL)
assert log[-1]["type"] == "win" and log[-1]["grade"] == "A", log[-1]
print(f"通关：第 {st.t} 拍，{log[-1]['seconds']} 秒，评级 {log[-1]['grade']}，钻石 {log[-1]['gems']}")

# 2. 确定性：重放一遍，每个物理步的坐标都相同
st2, log2, frames2 = play(SOL)
assert log2 == log and frames2 == frames
print(f"确定性：两次重放 {len(frames)} 个物理步完全一致")

# 3. 火人不跳，一路往右走进水池 -> 死
st, log, _ = play({"fire": [["R"]] * 40, "water": [[]] * 40})
assert log[-1]["type"] == "death" and log[-1]["who"] == "fire" and log[-1]["by"] == "水池", log
print(f"死亡判定：火人第 {log[-1]['t']} 拍掉进水池；此前吃到岩浆上方的红钻：{st.gems['fire']} 颗")

# 4. 水人走进岩浆 -> 死
st, log, _ = play({"fire": [[]] * 40, "water": [["R"]] * 40})
assert log[-1]["type"] == "death" and log[-1]["who"] == "water" and log[-1]["by"] == "岩浆", log
print(f"死亡判定：水人第 {log[-1]['t']} 拍掉进岩浆")

# 5. 跳跃高度约 3.25 格（原版：初速 13.5、重力 26、步长 1/26）
st = kernel.load("adventure:1")
st.chars["fire"]["body"].position = (15.0, 26.7)
st.beat({})
fr = []
for k in [{"J"}] + [set()] * 6:
    st.beat({"fire": k}, fr)
h = 26.7 - min(f["fire"][1] for f in fr)
assert 3.1 < h < 3.4, h
print(f"跳跃高度：{h:.2f} 格")

# 6. 拉杆：开局关着、平台1 在原位；解法里被火人往左撞开后平台降 3 格
st = kernel.load("adventure:1")
assert st.platforms[0]["disp"] == 0 and st.levers[0]["lean"] == 1
st, log, _ = play(SOL, 130)
assert any(e["type"] == "lever" and e["on"] for e in log) and abs(st.platforms[0]["disp"] - 3) < 0.01
print("拉杆：撞开后平台1 下降 3 格")

# 7. 还没实现的机关会明确报错，不会悄悄跑错
try:
    kernel.load("adventure:2")
    raise AssertionError("应该报错")
except NotImplementedError as e:
    print("未实现的关卡：", e)

ok = []
for lv in json.load(open(kernel.LEVELS_JSON, encoding="utf-8"))["levels"]:
    try:
        kernel.Game(lv)
        ok.append(f"{lv['mode']}:{lv['level']}")
    except NotImplementedError:
        pass
print("目前能加载的关卡：", " ".join(ok))
print(kernel.render(kernel.load("adventure:1")))

# 8. 重来：任一人按“重来”，这一段立刻结束并发出 retry 事件，后面的按键作废
st = kernel.load("adventure:1")
rep = []
ev = kernel.run_segment(st, {"fire": [["右", 3]], "water": [["左", 2], ["重来", 1], ["右", 5]]}, rep)
assert ev[-1]["type"] == "retry" and ev[-1]["who"] == "water" and st.t == 2, ev
assert kernel.expand([["右", 2], ["重来", 1], ["左", 4]]) == [{"R"}, {"R"}, {"P"}]
print("重来：水人在第", ev[-1]["t"], "拍后按了重来，火人剩下的按键作废")
