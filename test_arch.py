#!/usr/bin/env python
"""架构契约验证：四个原理级重构点（2D 拓扑眼睛 / 小脑意图原语 / 事件驱动调度与同步 / 端到端冒烟）。

    python test_arch.py

每项打印一行：
  PASS     锁定的接口在，行为符合契约
  FAIL     接口在但行为不符合契约（或前提不成立）；下面缩进的是诊断
  PENDING  锁定的接口还没落盘（并行代理还在写），不算失败

只读仓库代码。临时文件、smoke 输出全在系统临时目录，不写 实战记录/。
"""
import contextlib
import glob
import importlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

CASES = []        # (组, 名字, 函数)
RESULTS = []      # (组, 名字, 状态, 诊断)
TMP = tempfile.mkdtemp(prefix="test_arch_")
_mods = {}


class Pending(Exception):
    """锁定的接口还没落盘。"""


def mod(name):
    """延迟导入：某个模块写坏了只影响它那一项，不拖垮整个测试。"""
    if name not in _mods:
        _mods[name] = importlib.import_module(name)
    return _mods[name]


def need(obj, attr, label):
    v = getattr(obj, attr, None)
    if v is None:
        raise Pending(f"{label} 还没落盘")
    return v


def case(group, name):
    def deco(fn):
        CASES.append((group, name, fn))
        return fn
    return deco


@contextlib.contextmanager
def fast_budget():
    """与 play.py 的 --mock 自测同一套找路预算（只省时间，流程照旧）。用完还原。"""
    f = mod("foresee")
    old = f.SKILL_ALL, f.WHOLE_ALL
    f.SKILL_ALL, f.WHOLE_ALL = 200, 500
    try:
        yield
    finally:
        f.SKILL_ALL, f.WHOLE_ALL = old


def quiet_run(level, brain, sub):
    """一局（临时目录），说话、打印都静音。"""
    play = mod("play")
    run = play.Run(level, os.path.join(TMP, sub), brain)
    run.emit = lambda text="": None
    return run


def scripted_brain(says):
    """假大脑：who 的第 k 个念头说 says[who][k]（没有就不说）。字段同 play.mock_brain。"""
    n = Counter()

    def brain(who, run, mode, round_i):
        k = n[who]
        n[who] += 1
        seq = says.get(who, [])
        return {"say": seq[k] if k < len(seq) else "", "plan": f"（测）第 {k + 1} 个打算",
                "board": f"- 测试 {who} 第 {k + 1} 个念头", "steps": []}
    return brain


def run_until(run, cond, limit):
    for _ in range(limit):
        if cond():
            return True
        run.tick()
    return cond()


# =====================================================================
# 测试 1：2D 拓扑眼睛（eyes.topology）
# =====================================================================
SPOILERS = ["攻略", "先推", "火人应该", "水人应该", "解法", "通关路线", "应该先"]


def topo(level, who):
    eyes = mod("eyes")
    need(eyes, "topology", "eyes.topology")
    return eyes.topology(mod("kernel").load(level), who)


@case("1 拓扑眼睛", "adventure:4 火/水视角：非空、不超过 30 行")
def t1_size():
    out = []
    for who in ("fire", "water"):
        txt = topo("adventure:4", who)
        assert isinstance(txt, str) and txt.strip(), f"{who} 视角返回空"
        n = len(txt.strip().splitlines())
        assert n <= 30, f"{who} 视角 {n} 行，超过 30"
        out.append(f"{who} {n} 行")
    return "；".join(out)


@case("1 拓扑眼睛", "列 19 竖墙 + 行 7–27 的隔断（不能误判成行 16–27）")
def t1_wall():
    txt = topo("adventure:4", "fire")
    assert "19" in txt and "墙" in txt, f"没提到列 19 的墙。全文：\n{txt}"
    assert re.search(r"7\s*[-–—~到至]\s*(行\s*)?27", txt), f"没有行 7–27 的隔断信息。全文：\n{txt}"
    assert not re.search(r"16\s*[-–—~到至]\s*(行\s*)?27", txt), f"仍误判成行 16–27。全文：\n{txt}"
    return "列 19 墙 + 行 7–27 都在"


@case("1 拓扑眼睛", "火在列 19 墙左侧、水在墙右侧，且说明被墙隔开")
def t1_sides():
    # adventure:4 开局：火 列 13（墙左），水 列 25（墙右）
    for who, x in (("fire", 13), ("water", 25)):
        txt = topo("adventure:4", who)
        assert "墙" in txt and ("隔" in txt or "两侧" in txt or "两边" in txt), f"{who} 视角没说被墙隔开。全文：\n{txt}"
        assert str(x) in txt, f"{who} 视角没写出自己在列 {x}。全文：\n{txt}"
    return "两个视角都写了墙 + 隔开 + 各自所在列"


@case("1 拓扑眼睛", "零剧透：不含攻略 / 先推 / 火人应该 等泄露词")
def t1_spoil():
    for who in ("fire", "water"):
        txt = topo("adventure:4", who)
        hit = [w for w in SPOILERS if w in txt]
        assert not hit, f"{who} 视角含剧透词 {hit}"
    return "无剧透词"


@case("1 拓扑眼睛", "adventure:1 火视角：不崩溃、返回合理文本")
def t1_adv1():
    txt = topo("adventure:1", "fire")
    assert isinstance(txt, str) and txt.strip(), "返回空"
    return f"{len(txt.strip().splitlines())} 行"


# =====================================================================
# 测试 2：小脑意图原语（macro.WaitUntil / Lever / GoTo 过程回报）
# =====================================================================
def _wu_cls():
    return need(mod("macro"), "WaitUntil", "macro.WaitUntil")


@case("2 小脑意图", "macro.WaitUntil 存在且可构造")
def t2_exists():
    cls = _wu_cls()
    w = cls("any", max_beats=5)
    assert w is not None
    return "WaitUntil(\"any\", max_beats=5) 可构造"


@case("2 小脑意图", "WaitUntil.wake(reason) 立刻把 done 置为 (reason, False)")
def t2_wake():
    mc = mod("macro")
    st = mod("kernel").load("adventure:4")
    w = _wu_cls()("any", max_beats=5).start(st.p["fire"])
    assert w.done is None, "刚构造就已经 done"
    w.wake("对方说了话")
    assert w.done == ("对方说了话", False), f"done = {w.done!r}"
    return "done == ('对方说了话', False)"


@case("2 小脑意图", "WaitUntil(\"any\", max_beats=5) 超时 5 拍自动结束")
def t2_timeout():
    st = mod("kernel").load("adventure:4")
    p = st.p["fire"]
    w = _wu_cls()("any", max_beats=5).start(p)
    for _ in range(5):
        w.after(p, st, "fire")
    assert w.done is not None, f"5 拍后仍没结束（done={w.done!r}）"
    return f"5 拍后 done = {w.done!r}"


@case("2 小脑意图", "macro.menu(st, 'fire') 菜单里有 WaitUntil 选项")
def t2_menu():
    mc = mod("macro")
    _wu_cls()
    st = mod("kernel").load("adventure:4")
    st.beat({})                                    # 先落一拍站到地上（同 World.new_life）
    items = mc.menu(st, "fire")
    names = [n for n, _m in items]
    assert any(isinstance(m, mc.WaitUntil) for _n, m in items), f"菜单里没有 WaitUntil。选项：{names}"
    return "菜单含 WaitUntil"


@case("2 小脑意图", "冒险4开局火人的【试一下】明确写出走法都试完了")
def t2_fire_whole_menu():
    play, prompts = mod("play"), mod("prompts")
    run = quiet_run("adventure:4", scripted_brain({}), "t2_fire_whole_menu")
    text = prompts._try_section(run, "fire")
    assert "走法都试完了" in text, "火人开局菜单没有说明身体已试完走法"
    assert "不管走多远" in text, "完整可达清单缺少范围说明"
    return "火人开局菜单含穷尽说明和可达清单"


@case("2 小脑意图", "冒险4拉杆/平台名称稳定，配对关系不由名称序号泄露")
def t2_gadget_names():
    kernel, eyes, imagine = mod("kernel"), mod("eyes"), mod("imagine")
    st = kernel.load("adventure:4")
    names = eyes.gadget_names(st)
    assert names == eyes.gadget_names(kernel.load("adventure:4")), "新一局的机关名称不稳定"
    checked = 0
    for i, lever in enumerate(st.levers):
        j = next((j for j, plat in enumerate(st.platforms) if plat is lever.get("platform")), None)
        if j is None:
            continue
        lever_order = eyes.LEVER_NAMES.index(names[0][i])
        plat_order = eyes.PLAT_NAMES.index(names[1][j])
        assert lever_order != plat_order, f"拉杆{names[0][i]} 与所连平台{names[1][j]} 同序号"
        checked += 1
    assert checked == len(st.platforms), f"只核对了 {checked}/{len(st.platforms)} 组机关"
    for i, name in enumerate(names[0]):
        kind, target = imagine._where(st, "fire", "fire", f"拉杆{name}")
        assert kind == "lever" and target is st.levers[i], f"想一想没认出纯名称拉杆{name}"
    for i, name in enumerate(names[1]):
        kind, target = imagine._where(st, "fire", "fire", f"平台 {name}")
        assert kind == "plat" and target == i, f"想一想没认出纯名称平台{name}"
    named_st = kernel.load("adventure:4")
    did, bad, _hurt, changed = imagine.setup(named_st, "fire", f"拉杆{names[0][0]}倒向右")
    assert changed and not bad and f"拉杆{names[0][0]}" in did[0], f"想一想摆杆没保留稳定名：{did}/{bad}"
    _pos, how = imagine._place(st, "fire", "fire", f"我在平台 {names[1][0]}上")
    assert f"平台{names[1][0]}" in how, f"想一想的推演结果丢了平台名：{how}"
    return f"{checked} 组配对名称稳定且不共序号"


@case("2 小脑意图", "foresee.Seer.macro_menu 含 WaitUntil 的手感试跑不报错")
def t2_macro_menu():
    mc = mod("macro")
    foresee = mod("foresee")
    cls = _wu_cls()
    with fast_budget():
        real = foresee.fork("adventure:4", [])
        seer = foresee.Seer("adventure:4")
        om = mc.Wait(None).start(real.p["water"])
        menu, _cant = seer.macro_menu(real, "fire", None, om)
    assert all(isinstance(s, str) for _n, _m, s in menu), "手感结果不是字符串"
    wu = [(n, s) for n, m, s in menu if isinstance(m, cls)]
    assert wu, f"手感菜单里没有 WaitUntil 项（共 {len(menu)} 项）"
    return f"{len(menu)} 项手感，WaitUntil 项：{wu[0][1][:60]}"


@case("2 小脑意图", "adventure:4 火：GoTo(Lever(0, st, -1))→拉杆倒向左 且 火着地")
def t2_lever_ground():
    world = mod("world")
    mc = mod("macro")
    common = mod("common")
    W = world.World("adventure:4")                 # 与真跑同一套：真局面 + 影子
    lever = mc.Lever(0, W.st, -1)
    om = mc.Wait(None).start(W.st.p["water"])
    replan = lambda goal: W.seer.replan(W.st, "fire", goal, om)   # noqa: E731
    plan = replan(lever)
    assert plan is not None, "身体想不出去拉杆的走法"
    m = mc.GoTo(lever).set_plan(plan).start(W.st.p["fire"])
    end = None
    for _ in range(400):
        ev = W.beat({"fire": m.keys(W.st.p["fire"]), "water": set()})
        assert not any(e["type"] == "death" for e in ev), f"火死了（拍 {W.st.t}）"
        end, _refit, _note = mc.advance(m, W.st.p["fire"], W.st, "fire", replan, W.st.t,
                                        common.RETRY_BEATS, common.FIX_MAX)
        if end:
            break
    assert end is not None, "400 拍内没做完（拉杆没到）"
    assert not end[1], f"身体做完时报了意外：{end[0]}"
    lean = W.st.levers[0]["lean"]
    assert lean == -1, f"拉杆没倒向左（lean={lean}）；结束于：{end[0]}"
    p, ch = W.st.p["fire"], W.st.chars["fire"]
    assert p["ground"], f"结束动作时火还没着地（拍 {W.st.t}）"
    assert abs(p["vx"]) < 2, f"结束动作时火还没站稳（vx={p['vx']:.2f}）"
    assert not ch["jump_held"], "结束动作时跳键还按着"
    assert abs(p["x"] - W.st.levers[0]["x"]) < 1.0, "测试没有覆盖仍在拉杆触发区内的完成"
    return f"拉杆 lean=-1，火在触发区内站稳后结束于拍 {W.st.t}：{end[0]}"


@case("2 小脑意图", "GoTo 完成结果字符串含经过平台的过程摘要（不是纯黑盒）")
def t2_summary():
    world = mod("world")
    mc = mod("macro")
    common = mod("common")
    W = world.World("adventure:4")
    lever = mc.Lever(0, W.st, -1)
    om = mc.Wait(None).start(W.st.p["water"])
    replan = lambda goal: W.seer.replan(W.st, "fire", goal, om)   # noqa: E731
    plan = replan(lever)
    assert plan is not None, "身体想不出去拉杆的走法"
    m = mc.GoTo(lever).set_plan(plan).start(W.st.p["fire"])
    end = None
    for _ in range(400):
        W.beat({"fire": m.keys(W.st.p["fire"]), "water": set()})
        end, _r, _n = mc.advance(m, W.st.p["fire"], W.st, "fire", replan, W.st.t,
                                 common.RETRY_BEATS, common.FIX_MAX)
        if end:
            break
    assert end is not None, "400 拍内没做完"
    txt = end[0]
    assert "平台" in txt or "经过" in txt, f"完成结果没有过程摘要，只有：{txt!r}"
    return f"完成结果：{txt}"


# =====================================================================
# 测试 3：事件驱动调度与通信同步（play.Run + prompts）
# =====================================================================
@case("3 调度与同步", "进门停顿有两轮交流，调度器不会再额外开第三轮")
def t3_no_double_think():
    with fast_budget():
        run = quiet_run("adventure:4", scripted_brain({}), "t3_pause")
        run.play(3)
    th0 = [x for x in run.rec.thoughts if x["t0"] == 0]
    per = Counter(x["who"] for x in th0)
    assert per == Counter({"fire": 2, "water": 2}), f"t0=0 应各有两轮、没有额外念头：{dict(per)}"
    return f"t0=0 的念头：{dict(per)}"


@case("3 调度与同步", "停顿第二轮的模型提示能听到双方第一轮说的话")
def t3_pause_chat():
    run = quiet_run("adventure:4", scripted_brain({
        "fire": ["FIRE_FIRST", "FIRE_SECOND"],
        "water": ["WATER_FIRST", "WATER_SECOND"],
    }), "t3_pause_chat")
    with fast_budget():
        run.pause("测试停顿")
    assert len(run.rec.pauses[-1]["rounds"]) == 2, "停顿没有记录两轮"
    with open(run.rec.path("prompts.jsonl"), encoding="utf-8") as f:
        prompts = [json.loads(line) for line in f]
    for who, first_other in (("fire", "WATER_FIRST"), ("water", "FIRE_FIRST")):
        own = [p for p in prompts if p.get("who") == who and p.get("mode") == "brain"]
        assert len(own) == 2, f"{who} 收到 {len(own)} 条停顿提示，不是两轮"
        assert first_other in own[1]["user"], f"{who} 第二轮没听到对方第一轮的话"
    return "双方第二轮提示均含对方第一轮的话"


LONG = "我在这边等你，你先把左边那根杆拉下来，我再去按按钮，别急，慢慢来就好的哈哈哈哈哈哈哈哈哈哈哈哈哈哈哈哈哈哈"


def _speak_run():
    """火第 1 个念头说“好的”（2 字），第 2 个念头说 LONG（50 字，会被 SAY_CHARS 截断）。水不说话。"""
    with fast_budget():
        run = quiet_run("adventure:4", scripted_brain({"fire": ["好的", LONG]}), "t3_say")
        ok = run_until(run, lambda: len([r for r in run.rec.talk if r["who"] == "fire"]) >= 2, 300)
    return run, ok


@case("3 调度与同步", "说话送达延迟 ≤ 3 拍（短话与长话均解耦实时送达，不锁嘴）")
def t3_delay():
    common = mod("common")
    run, ok = _speak_run()
    rows = [r for r in run.rec.talk if r["who"] == "fire"]
    assert ok and len(rows) >= 2, f"火没说够两句（{len(rows)} 句）"
    notes = []
    for r in rows:
        d = r["end"] - r["beat"]
        assert d <= 3, f"{len(r['say'])} 字的话送达延迟 {d} 拍（应 ≤3 拍）"
        assert d == common.SPEAK_DELAY, f"{len(r['say'])} 字的话 {d} 拍，不等于 SPEAK_DELAY={common.SPEAK_DELAY}"
        notes.append(f"{len(r['say'])} 字 {d} 拍")
    return "；".join(notes)


@case("3 调度与同步", "说完后立刻 prompts.heard(run, 'water') 仍能听见（修复 HEAR_BEATS < 说话时长）")
def t3_heard_after_speech():
    prompts = mod("prompts")
    run, ok = _speak_run()
    rows = [r for r in run.rec.talk if r["who"] == "fire"]
    assert ok and len(rows) >= 2, "火没说够两句"
    row = rows[1]
    run_until(run, lambda: run.rec.now() >= row["end"], 400)
    h = prompts.heard(run, "water")
    assert row["say"] in h, (f"说完（{len(row['say'])} 字，说了 {row['end'] - row['beat']} 拍）后立刻听，"
                             f"没听见。heard 返回：{h!r}")
    return f"说完即听见（{len(row['say'])} 字）"


@case("3 调度与同步", "水在 WaitUntil 守候时，火说话能唤醒水（水不傻等到超时）")
def t3_wake():
    mc = mod("macro")
    cls = _wu_cls()
    run = quiet_run("adventure:4", scripted_brain({"fire": ["你去按那个按钮"]}), "t3_wake")
    wu = cls("any", max_beats=100).start(run.st.p["water"])
    run.people["water"].cur = wu
    limit = 60
    with fast_budget():
        run.pause("测试开局")
        run.say("fire", "你去按那个按钮")          # 火开口：走正常的说话通道（要花时间，说完水才听到）
        woke = run_until(run, lambda: wu.done is not None, limit)
    assert woke, f"{limit} 拍内水没被唤醒（WaitUntil 仍在等）"
    assert wu.done[0] and "超时" not in str(wu.done[0]), f"水是超时结束的：{wu.done!r}"
    return f"水在拍 {run.st.t} 被唤醒：{wu.done[0]}"


@case("3 调度与同步", "restart() 时旧命动作归属上一条命（不错标成第 2 条命）")
def t3_restart_life():
    play = mod("play")
    with fast_budget():
        run = quiet_run("adventure:1", play.mock_brain({"fire": ["往右一直走"], "water": ["站着不动"]}),
                        "t3_death")
        run.play(60)
    assert run.deaths >= 1, "前提不成立：60 拍内没死，测不了"
    lives = []
    for w in ("fire", "water"):
        for e in run.people[w].deeds:
            if "回到入口了" in e["what"]:
                lives += [when[0] for when in e["when"]]
    assert lives, "没有“回到入口了”的动作记录，测不了"
    expected = list(range(1, run.deaths + 1))
    got = sorted(set(lives))
    assert got == expected, f"死过 {run.deaths} 次，旧命动作应归属第 {expected} 条命，实际标成了第 {got} 条命（共 {len(lives)} 条）"
    return f"死 {run.deaths} 次，{len(lives)} 条旧命动作准确归属第 {got} 条命"


@case("3 调度与同步", "prompts.brain_context 已接入拓扑结构段（topology 原文在里面）")
def t3_brain_topology():
    prompts = mod("prompts")
    need(mod("eyes"), "topology", "eyes.topology")
    run = quiet_run("adventure:4", scripted_brain({}), "t3_ctx")
    ctx = prompts.brain_context(run, "fire")
    tp = topo("adventure:4", "fire").strip()
    assert tp in ctx or "拓扑" in ctx, "脑子看的文字里没有拓扑结构段"
    return "拓扑段已在脑子看的文字里" + ("（原文照搬）" if tp in ctx else "（有标题，原文不完全一致）")


@case("3 调度与同步", "me.imagined 非空时，脑子看的文字带“仅是脑内假设 / 现实未执行”隔离提醒")
def t3_isolation():
    prompts = mod("prompts")
    run = quiet_run("adventure:4", scripted_brain({}), "t3_iso")
    run.people["fire"].imagined = ["你想：要是拉杆倒向左，平台会降到行 25。\n结果：（脑内推演，没真的执行）"]
    ctx = prompts.brain_context(run, "fire")
    assert "上个念头最后想的" in ctx, "想一想的答案没进脑子看的文字"
    kw = ["脑内", "假设", "未执行", "没执行", "没有真", "不是真", "想象"]
    hit = [k for k in kw if k in ctx]
    assert hit, "想一想的答案前后没有隔离提醒（缺：脑内假设 / 现实未执行）"
    return f"命中：{hit}"


# =====================================================================
# 测试 4：端到端冒烟（--mock / --mock-death，0 崩溃、0 泄漏）
# =====================================================================
def _smoke(args, sub):
    out = os.path.join(TMP, sub)
    os.makedirs(out, exist_ok=True)
    p = subprocess.run([sys.executable, os.path.join(HERE, "play.py"), *args, "--out", out],
                       capture_output=True, timeout=900, cwd=HERE,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    so, se = p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    assert p.returncode == 0, f"退出码 {p.returncode}，stderr 末尾：\n{se[-1000:]}"
    assert "Traceback" not in so + se, "输出里有 Traceback"
    sums = glob.glob(os.path.join(out, "**", "summary.json"), recursive=True)
    assert len(sums) == 1, f"summary.json 应有 1 个，实际 {len(sums)} 个"
    return json.load(open(sums[0], encoding="utf-8"))


@case("4 端到端", "--mock adventure:4 40 拍：0 崩溃、0 泄漏")
def t4_mock():
    S = _smoke(["--mock", "--level", "adventure:4", "--max-beats", "40"], "smoke_mock")
    assert S["leaks"] == 0, f"泄漏 {S['leaks']} 处"
    assert S["beats"] >= 35, f"只跑了 {S['beats']} 拍（应接近 40）"
    return f"{S['beats']} 拍，死 {S['deaths']}，泄漏 0，花费 ${S['cost_usd']}"


@case("4 端到端", "--mock-death adventure:1 30 拍：0 崩溃、0 泄漏、会死并走重来流程")
def t4_mock_death():
    S = _smoke(["--mock-death", "--level", "adventure:1", "--max-beats", "30"], "smoke_death")
    assert S["leaks"] == 0, f"泄漏 {S['leaks']} 处"
    assert S["beats"] >= 25, f"只跑了 {S['beats']} 拍"
    assert S["deaths"] >= 1, "30 拍内没死（火一直往右应当会死）"
    return f"{S['beats']} 拍，死 {S['deaths']}，泄漏 0"


@case("3 调度与同步", "站着没事做：同一人相邻念头的 t0 间隔 ≤ IDLE_THINK_BEATS + THINK_DELAY + 2（不用等 6 秒兜底）")
def t3_idle_think():
    # 假大脑不给步子也不说话，身体一直“站着不动”。上限：空闲 IDLE_THINK_BEATS 拍后开念头，念头 THINK_DELAY 拍后生效，
    # 再留 2 拍余量给“动作刚做完、MIN_THINK_GAP”之类的调度偏差。
    play, common = mod("play"), mod("common")
    with fast_budget():
        run = quiet_run("adventure:4", scripted_brain({}), "t3_idle")   # 不说话：不然每句话都会唤醒对方，测不到空闲
        run.play(80)
    cap = common.IDLE_THINK_BEATS + common.THINK_DELAY + 2
    notes = []
    for w in ("fire", "water"):
        ts = [x["t0"] for x in run.rec.thoughts if x["who"] == w]
        gaps = [b - a for a, b in zip(ts, ts[1:])]
        assert len(ts) >= 4, f"{w} 80 拍只想了 {len(ts)} 次：{ts}"
        assert all(g <= cap for g in gaps), f"{w} 念头间隔超过 {cap} 拍：t0={ts}"
        notes.append(f"{w} {len(ts)} 个念头，最大间隔 {max(gaps)}")
    return "；".join(notes) + f"（上限 {cap}）"


@case("4 端到端", "模型调用 HTTP 402：局停下、summary.stopped 非空、拍数远小于 max-beats（不连 OpenRouter）")
def t4_fatal_402():
    import urllib.error
    import io
    models, play = mod("models"), mod("play")
    old = models.Models._post
    old_backend = models.BACKEND

    def boom(self, body):
        raise urllib.error.HTTPError("http://x", 402, "Payment Required", {}, io.BytesIO(b'{"error":"no credits"}'))
    # This is an OpenRouter HTTP 402 regression test. Keep it on the mocked
    # backend even when the user's default is the Claude subscription.
    models.BACKEND = "openrouter"
    models.Models._post = boom
    try:
        with fast_budget():
            run = quiet_run("adventure:4", None, "t4_402")
            S = run.play(200)
    finally:
        models.Models._post = old
        models.BACKEND = old_backend
    assert S["stopped"] and "402" in S["stopped"], f"stopped={S['stopped']!r}"
    assert S["beats"] < 50, f"停得太晚：跑了 {S['beats']} 拍"
    assert len(run.rec.pauses[0]["rounds"]) == 1, "额度错误后还继续发起停顿的第二轮"
    return f"跑了 {S['beats']} 拍就停：{S['stopped'][:40]}"


@case("4 端到端", "Claude 限额或订阅调用错误只尝试一次，后续请求不再启动子进程")
def t4_claude_limit_stop():
    models = mod("models")
    old_backend, old_run = models.BACKEND, models.subprocess.run
    models.BACKEND = "claude"
    client = models.Models(None, None, lambda _text="": None)
    try:
        for failure, expected in (("You've hit your 5-hour limit · resets 3:30am · out of usage credits", "5-hour limit"),
                                  ("Not logged in · run claude auth login", "Claude 订阅调用失败")):
            calls = []

            def fake_run(cmd, **kwargs):
                calls.append(cmd)
                result = {"type": "result", "is_error": True, "result": failure}
                return models.subprocess.CompletedProcess(cmd, 1, stdout=json.dumps(result) + "\n", stderr="")

            models.subprocess.run = fake_run
            client = models.Models(None, None, lambda _text="": None)
            result, raw = client._once("fire", [
                {"role": "system", "content": "test"},
                {"role": "user", "content": "test"},
            ], "brain", 0)
            assert result is None and raw is None
            assert client.fatal and expected in client.fatal, f"fatal={client.fatal!r}"
            try:
                client.call("fire", [], "brain", 1)
            except RuntimeError:
                pass
            else:
                raise AssertionError("fatal 状态下模型调用没有被拒绝")
            assert len(calls) == 1, f"订阅错误后仍启动了 {len(calls)} 次 Claude 子进程"
            client.shutdown()
    finally:
        models.subprocess.run = old_run
        models.BACKEND = old_backend
    return "五小时限额与未登录错误后均只启动一次 Claude 子进程"


@case("3 调度与同步", "prompts.BRAIN_IF 不含“收尾可以直接点”，含“站着没事做”")
def t3_prompt_facts():
    p = mod("prompts")
    assert "收尾可以直接点" not in p.BRAIN_IF, "提示里还在推着她去守候"
    assert "站着没事做" in p.BRAIN_IF, "唤醒原因里没写“站着没事做”"
    assert "守候醒来后重新判断自己还能做的事" in p.BRAIN_IF, "短时等候后未提醒继续判断自己的事"
    return "ok"


# =====================================================================
# 测试 5：空中换步子 / 假安全到达 / 原地等会死
# =====================================================================
@case("5 身体安全", "新点的步子全被跳过：旧的“去哪儿”停掉，换成站着不动")
def t5_cancel_old():
    mc = mod("macro")
    with fast_budget():
        run = quiet_run("adventure:4", scripted_brain({}), "t5_cancel")
        me = run.people["fire"]
        old = mc.GoTo(mc.Floor(27, 1, 2)).wait_for().start(run.st.p["fire"])
        run.begin("fire", old, "测试")
        me.steps, me.switch = [(("do", "没有这个动作"), "没有这个动作", "")], True
        out = run.next_step("fire")
    assert out.get("skipped") == ["没有这个动作"], f"out={out}"
    assert isinstance(me.cur, mc.Wait) and me.cur.done is None, f"旧动作还在做：{me.cur.name}"
    assert run.rec.macros[-1]["end"] == "没做完就换了（点的步子没做成）", run.rec.macros[-1]
    return "旧 GoTo 已停，换成站着不动"


@case("5 身体安全", "半空点空中动作立刻换；点地面动作等落地")
def t5_air_switch():
    mc = mod("macro")
    with fast_budget():
        run = quiet_run("adventure:4", scripted_brain({}), "t5_air")
        me = run.people["fire"]
        run.begin("fire", mc.Jump("R").start(run.st.p["fire"]), "测试")
        run.tick()
        assert not run.st.p["fire"]["ground"] and me.cur.done is None, "前提不成立：火没在半空"
        jump = me.cur
        me.steps, me.switch = [(("do", "原地起跳"), "原地起跳", "")], True
        run.tick()
        assert me.cur is jump and me.switch and me.steps, "半空点地面动作不该动手上的动作"
        assert not run.st.p["fire"]["ground"], "前提不成立：火已经落地"
        me.steps, me.switch = [(("do", "空中按左"), "空中按左", "")], True
        run.tick()
    assert isinstance(me.cur, mc.Air) and me.cur.d == "L", f"半空没换成空中按左：{me.cur.name}"
    return "地面动作等落地，空中按左当拍生效"


def _slide_state():
    """第 1 关火人在水池左边、正往右跳跑的一刻（做完“走到某列”一松手就飞进水里）。"""
    r, n, j = {"R"}, set(), {"R", "J"}
    life = [{"fire": k, "water": n} for k in [r] * 15 + [j, r]]
    return mod("foresee").fork("adventure:1", life)


@case("5 身体安全", "到达后松手就死的走法 plan_many 不选；手感尾迹报死")
def t5_fake_safe():
    f, mc = mod("foresee"), mod("macro")

    class Dash(mc.Goal):
        name = "冲过池子边"

        def done(self, g, who):
            p = g.p[who]
            return 25.2 <= p["x"] <= 25.5 and p["y"] < 25.5 and p["vx"] > 6

    g = _slide_state()
    before = dict(g.p["fire"])
    real = f._safe_after
    f._safe_after = lambda *a: True
    try:
        unfiltered = f.plan_many(g, "fire", [Dash()], max_nodes=200)
    finally:
        f._safe_after = real
    assert 0 in unfiltered, "前提不成立：不过滤时也找不到这条走法"
    found = f.plan_many(g, "fire", [Dash()], max_nodes=200)
    assert 0 not in found, f"假安全走法仍被选中：{found}"
    walk = mc.Walk("R", before["x"] + 0.1).start(g.p["fire"])
    said = f.run_macro(g, "fire", walk, None)
    assert "到了列" in said and "掉进水池，死（" in said, f"尾迹没报死：{said}"
    return said


@case("5 身体安全", "转入原地等且站着会死：写进见闻、紧急唤醒，隔 1 拍就能重想")
def t5_wait_death():
    mc, play = mod("macro"), mod("play")
    with fast_budget():
        run = quiet_run("adventure:4", scripted_brain({}), "t5_wait")
        run.world.stand = lambda who, other: "0.4 秒掉进水池，死（列 1.0）"
        me = run.people["fire"]
        goal = mc.GoTo(mc.Floor(4, 1, 2))
        run.foresight("fire")
        run.world.cant["fire"] = [goal]
        me.steps, me.switch = [(mc.key_of(goal), goal.name, "")], True
        run.next_step("fire")
        assert me.cur.waiting, "前提不成立：没转入原地等"
        assert play.URGENT in me.wake_reasons, me.wake_reasons
        assert any(s.startswith("原地等下去会死（") for s in me.seen), me.seen
        me.last_think = run.st.t
        assert not run.should_think("fire"), "同一拍不该重想"
        me.last_think = run.st.t - 1
        assert run.should_think("fire"), "隔 1 拍应能重想"
    with fast_budget():
        calm = quiet_run("adventure:4", scripted_brain({}), "t5_calm")
        calm.check_wait("fire")                      # 真手感：开局站着不会死
    assert not calm.people["fire"].wake_reasons, calm.people["fire"].wake_reasons
    return "会死时紧急唤醒，不会死时不唤醒"


# =====================================================================
def main():
    groups = []
    try:
        for group, name, fn in CASES:
            status, detail = "PASS", ""
            try:
                detail = fn() or "ok"
            except Pending as e:
                status, detail = "PENDING", str(e)
            except AssertionError as e:
                status, detail = "FAIL", str(e) or "断言失败"
            except Exception as e:  # noqa: BLE001 —— 任何异常都记成失败，附上位置
                status = "FAIL"
                detail = f"{type(e).__name__}: {e}\n" + "".join(traceback.format_tb(e.__traceback__)[-2:])
            RESULTS.append((group, name, status, detail))
            head = str(detail).splitlines()[0] if str(detail).strip() else ""
            line = f"[{status:7}] {group} | {name}"
            if status == "FAIL":
                print(line + "\n          " + str(detail).replace("\n", "\n          "))
            else:
                print(line + f"  —  {head}")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)

    c = Counter(s for _g, _n, s, _d in RESULTS)
    print()
    print(f"汇总：PASS {c['PASS']}  FAIL {c['FAIL']}  PENDING {c['PENDING']}  （共 {len(RESULTS)} 项）")
    for g, n, s, d in RESULTS:
        if s == "FAIL":
            print(f"  FAIL  {g} | {n}")
    for g, n, s, d in RESULTS:
        if s == "PENDING":
            print(f"  PENDING  {g} | {n}：{d}")
    return 1 if c["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
