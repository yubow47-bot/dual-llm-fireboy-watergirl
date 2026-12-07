"""给脑子看的文字。只读局面、人、记录，不改任何东西。

这里不写任何攻略：不写“水会杀死火”，不写门在哪，不写拉杆管什么，不替她们定去哪儿。
身体常识（我是火、她是水、我能走能跳多远）写在人设里；眼睛（eyes.py）和身体（foresee.py）只说看得见、试得出的事实。
"""
import math
import os

import eyes
import macro as mc
from common import HEAR_BEATS, MAX_STEPS, OTHER, SAY_CHARS, SEEN
from models import DREAM_ROUNDS, PAUSE_DREAM_ROUNDS

SAY_RULE = f"""【说话】
你说的话是边玩边对她说出口的话，不是报告。你们看的是同一块屏幕，她看得见你在哪、在干嘛，不用报位置。
你一说出口，大约 0.4 秒她就听到了，最多再过 2 秒她就会想到这句；她说的话你也一样。
一句最多约 {SAY_CHARS} 个字（太长会在标点处被截掉，只说出前半句），边玩边说，短点更像人话。
- 句子别写完整写规范，想到半句就说；感叹号问号可以连打，逗号能省就省，句号不打，标点跟情绪走不跟语法走
- 可以说废话、跑题：附和、重复她的话、突然岔到别的事再绕回来都行，不用每句都推进
- 有偏好有偏见：喜欢什么、讨厌什么、觉得谁对谁错，直说，不装中立不端水
- 可以不知道、不接、不理：没看懂就说没看懂；不想接就“嗯”“哦”，或者干脆不回
- 说的要和你的打算、你身体正在做的事对得上，别嘴上说去、身上站着
没什么要说就不写。"""

_BRAIN_IF = """【你在想】
你不是每隔 2 秒被迫想一次，而是有事才想：身体的动作做完了、出了意外、守候结束了、身体站着没事做，她对你说话了，机关动了，
或者好一阵没想了。想完大约 0.4 秒就生效；你看到的是这个念头开始那一刻的样子（要是想的时候拉杆被动过、你掉到了下面，
按旧位置定的盲走盲跳身体不硬做，会让你马上基于现在重想）。
你和她看着同一块屏幕：她在哪、在干嘛、按钮压没压、平台停没停，你随时看得见，用不着等她说。
对方的话是信息，不是命令或审批；答应等她只针对当前约好的短暂一件事，守候醒来后重新判断自己还能做的事，别因此一直原地等她。
你的身体照你点的步子做，一个做完接下一个；一次最多可以排 6 步。排着的都做完了，身体就站着不动，等你点新的。
“去哪儿”是身体自己找路过去：路上被撞了、平台走了，身体会从当下重找；暂时去不了，身体原地等着，能去了马上去。
太远太绕、身体想不出走法的地方去不了，要你拆成几段。走、跳、停、等照字面按，不刹车、不躲危险。
这一关随时可以按重来（原版的 P 键）：两个人立刻回到入口，机关全部回到开局的样子，计时清零；你们俩谁按都算，对方拦不住。
回一个 JSON：
{"plan": "接下来打算干什么（先去哪儿、拿什么、在哪儿等、要她做什么）",
 "steps": [编号, …],   身体接下来照着做的动作：从【试一下】里挑，按先后写编号，最多 6 个。
                       不写 = 身体接着做排着的；写了就换成这几个（第一个就是身体正在做的，接着做、不打断）。
                       到时候已经到了的跳过；会死的身体不做，告诉你
 "board": "你的思考板：整份重写，最多 12 行。第一行写“目标：……”，是你自己眼下想做成的事，做到了或想换了再改；后面记你摸清的地形、试出来的门道、吃过的亏、和她的约定",
 "say": "对她说的话（可不写）",
 "mood": "你此刻的心情，一两个词，自己定",
 "imagine": [……],     在脑子里想一想（可不写，一回最多 2 个）。写了，这份回话先不算数：马上把结果告诉你（游戏不往前走），
                       你看完再回一次完整的；一个念头里最多想 @N@ 回，不写 imagine 的那一份才算数。两种写法：
                       一句“要是……”：哪根拉杆倒向哪边、你站在哪儿、她站在哪儿，像“要是拉杆（列 x 行 y）倒向左，她站在 行 r 列 a–b”
                         （没说的照现在的样子）→ 那样的话（平台走到头以后）你和她各自不管走多远到得了哪儿；
                       把一串动作过一遍：{"我": ["步子", "步子", …], "她": ["步子", …]}，步子照【试一下】里的名字写，
                         现在去不了的地方也照那样写（“去 行 r 列 a–b 那块地”“把拉杆（列 x 行 y）推向左”…），还能写“站着等 N 秒”
                         → 从现在起两个人同时照着做，每一步怎样、在哪儿死了或卡住、跑完各在哪儿、还到得了哪儿
 "again": false}     true = 这一下就按重来

""" + SAY_RULE


def brain_if(rounds):
    """想一想一个念头里最多几回：停下来想（进门、死了、重来）时间本来停着，放宽（models.PAUSE_DREAM_ROUNDS）。"""
    return _BRAIN_IF.replace("@N@", str(rounds))


BRAIN_IF = brain_if(DREAM_ROUNDS)


def legend(who):
    if who == "fire":
        me, he, door = "f 你　w 大肥鱼", "F 红门（你的）", "W 蓝门（她的）"
        gems = "r 书（你的）　b 饭团（她的）"
    else:
        me, he, door = "w 你　f 小克", "W 蓝门（你的）", "F 红门（她的）"
        gems = "b 饭团（你的）　r 书（她的）"
    return "\n".join([
        "符号：",
        f"  {me}（人占一格，站在下面那格实心的上面）",
        "  # 实心：墙、地面、平台都是 #。能站的地方是 # 正上方那格；人在 # 下面时，头顶是实心的，顶不上去",
        "  . 空",
        "  ◣ ◢ 地面斜坡：斜面朝上，能从低处走上去、从高处走下来（◣ 左高右低，◢ 左低右高）",
        "  ◤ ◥ 天花板斜坡：斜面朝下，在头顶上，从下面上不去也穿不过去（它的顶面是平的，可以从上面站）",
        "  ~ 水　^ 岩浆　% 绿色毒池：都在地面那一行，人走进去就会碰到",
        f"  {gems}　{he}　{door}　L 拉杆　B 按钮　X 箱子（能推、能踩）　= 会动的平台",
        "坐标：列号从左往右，行号从上往下。人的“行 26.7”是身子中间，说明站在第 27 行、脚下是第 28 行。"])


def heard_yet(g, r):
    """这句话说完了没有（说完对方才听得到）。回到入口时没说完的话（cut）说不完了，不算。"""
    return not r.get("cut") and r.get("end", r.get("beat", 0)) <= g.rec.now()


def whole_map(g, who):
    """全图文字。按行分段写（“列 0–12 实心，列 13–37 空”），不用自己数第几个字符（tools/read_test.py 测过）。"""
    return "\n".join([legend(who), eyes.runs(g.st, who)] + status(g, who))


def status(g, who):
    st = g.st
    out = []
    for w in (who, OTHER[who]):
        p = st.p[w]
        name = "你" if w == who else SEEN[w]
        state = "站在地上" if p["ground"] else "在空中"
        out.append(f"{name}：列 {p['x']:.1f} 行 {p['y']:.1f}，横向速度 {p['vx']:+.1f}，{state}")
    gm, tot = st.gems, st.gems_total()
    o = OTHER[who]
    out.append(f"{eyes.ITEM[who]}：你捡了 {gm[who]}/{tot[who]}；{SEEN[o]}的{eyes.ITEM[o]}：她捡了 {gm[o]}/{tot[o]}")
    out.append(f"进来 {st.seconds():.1f} 秒了，死过 {g.deaths} 次、按过 {g.retries} 次重来（每次两个人一起回到入口）")
    return out


def progress_text(g, who):
    """精简进度（用于增量回合提示；人物实时位置在【眼下这一刻】）。"""
    st, o = g.st, OTHER[who]
    gm, tot = st.gems, st.gems_total()
    return (f"【当前进度】（附图是这一刻的画面，标着“你”的是你）\n"
            f"进来 {st.seconds():.1f} 秒（第 {st.t} 拍），死过 {g.deaths} 次、重来 {g.retries} 次；"
            f"{eyes.ITEM[who]} {gm[who]}/{tot[who]}，{SEEN[o]}的{eyes.ITEM[o]} {gm[o]}/{tot[o]}")


def body_text(g, who):
    """身体正在做什么、接下来排着什么（用现在菜单里的名字：平台在动，名字里的位置会变）。"""
    me, t = g.people[who], g.st.t
    om = me.open_macro
    since = f"（{(t - om['t0']) * 0.2:.1f} 秒前开始）" if om else ""
    out = f"正在做：{me.cur.name}{since}"
    if me.steps:
        now = {mc.key_of(m): n for n, m, _r in g.foresight(who)}
        out += "\n接下来排着：" + " → ".join(now.get(k, n) for k, n, _r in me.steps)
    else:
        out += "\n接下来没有排着的（这个做完身体就站着不动）"
    return out


def menu_text(g, who, include_cant=True, include_note=True):
    lines = [f"{i}. {n}：{r}" for i, (n, m, r) in enumerate(g.foresight(who), 1)]
    if include_cant:
        cant = [m.name for m in g.world.cant.get(who) or []]
        if cant:
            things = [c for c in cant if "那块地" not in c]
            floors = len(cant) - len(things)
            lines.append("（身体想不出走法、去不了的：" + "；".join(things)
                         + (f"{'；' if things else ''}还有 {floors} 块地" if floors else "") + "）")
    if include_note:
        o = OTHER[who]                         # 只说假设，不说她会怎样：真人看不到队友的将来
        lines.append(f"（以上都按{SEEN[o]}照她现在这个动作「{g.people[o].cur.name}」做完、然后站着来算）")
    return "\n".join(lines)


def whole_text(g, who):
    """身体把从这里出发的走法全试完了才说（地方开阔、试不完就不说，不下结论）。只说事实：哪些到得了、哪些到不了。"""
    o = OTHER[who]
    r = g.world.whole(who, g.people[o].cur)
    if r is None:
        return ""
    can, cant = r

    def short(names):
        things = [c for c in names if "那块地" not in c]
        floors = [c[2:-4] for c in names if "那块地" in c]
        if floors:
            things.append("地：" + "、".join(floors) if len(floors) <= 6 else f"还有 {len(floors)} 块地")
        return "；".join(things) or "（没有）"
    return (f"（身体把从这里出发的走法都试完了：所有按法、能到的局面一个不落；"
            f"{SEEN[o]}照她现在这个动作「{g.people[o].cur.name}」做完后站着、机关只照你自己碰的变）\n"
            f"不管走多远，你到得了的：{short(can)}\n到不了的：{short(cant)}")


def _try_section(g, who):
    """去重后的【试一下】：若 whole_text 已有全量可达/不可达清单，不再在 menu_text 里重复打印不可达目标。"""
    wh = whole_text(g, who)
    body = menu_text(g, who, include_cant=not wh, include_note=not wh)
    if wh:
        body += "\n" + wh
    return "【试一下：你的身体现在能做的动作，做下去会怎样】（最多看 3 秒）\n" + body


def heard_ago(g, r):
    """这句话是几秒前“听到”的：从她说完、你听到那一刻（end 拍）算起，不是从她开口算。"""
    return max(0, g.rec.now() - r.get("end", r.get("t", 0))) * 0.2


def heard(g, who):
    """听到的话：上个念头开始以来她说完的（至少最近 HEAR_BEATS 拍），和你自己上一条。
    过滤和“几秒前”都按她说完、你听到的那一刻（end）算：长句刚说完不会就过期。"""
    other = OTHER[who]
    out = []
    now = g.rec.now()
    since = min(g.people[who].last_think, now - HEAR_BEATS)
    # 只听这条命里说的：回到入口时间停着说的话（restart 之后的 pause）算新命，beat 就是 life_beat
    for r in [r for r in g.rec.talk if r["who"] == other and r["say"] and heard_yet(g, r)
              and r.get("beat", 0) >= g.life_beat][-6:]:
        if r.get("end", r.get("t", 0)) < since:
            continue
        out.append(f"{SEEN[other]}（{heard_ago(g, r):.1f} 秒前说完）：{r['say']}")
    mine = [r for r in g.rec.talk if r["who"] == who and r["say"] and r.get("beat", 0) >= g.life_beat][-1:]
    if mine:
        out.append(f"（你上一条：{mine[0]['say']}）")
    return "\n".join(out)


def recent(g, w, since):
    """w 从 since 拍到现在做了什么：屏幕上看得见的动作。"""
    h = [r for r in g.people[w].hist if r[0] > since]
    if not h:
        return ""
    a, b = h[0], h[-1]
    jumps = sum(1 for r in h if r[4])
    secs = (b[0] - a[0] + 1) * 0.2
    return (f"最近 {secs:.0f} 秒：从 列 {a[1]:.0f} 行 {a[2]:.0f} 到 列 {b[1]:.0f} 行 {b[2]:.0f}，"
            f"起跳 {jumps} 次，现在{'站着' if b[3] else '在空中'}")


def when_text(when):
    """[(第几条命, 秒)…] → “第 2 条命第 3.4、5.6 秒”，太多就说次数。"""
    by = {}
    for life, sec in when:
        by.setdefault(life, []).append(f"{sec:.1f}")
    return "，".join(f"第 {life} 条命第 {'、'.join(ss)} 秒" if len(ss) <= 3 else
                    f"第 {life} 条命 {len(ss)} 次（最近是第 {'、'.join(ss[-3:])} 秒）"
                    for life, ss in by.items())


def deeds_text(g, who, compact=False):
    """你做过的事：身体做过的动作和结果（同样的地方做同样的事、结果也一样，并成一条），待了多久，最高到过哪，踩过哪。只说事实。"""
    me, t, p = g.people[who], g.st.t, g.st.p[who]
    out = [f"{when_text(e['when'])}：{e['what']}" for e in me.deeds]
    by, bt = me.best
    if compact:
        out.append(f"最高到过 行 {by:.0f}（{(t - bt) * 0.2:.0f} 秒前）；当前 行 {p['y']:.0f}")
    else:
        out.append(f"你最高到过 行 {by:.0f}（{(t - bt) * 0.2:.0f} 秒前到的）；现在你在 行 {p['y']:.0f}")
        stay, jumps = me.lingering()
        if stay >= 3:
            out.append(f"你在这一带（左右 3 格内）已经待了 {stay:.0f} 秒，起跳了 {jumps} 次")
    rows = []
    for r in sorted(me.walked):
        cols = sorted(me.walked[r])
        spans, a = [], cols[0]
        for x, y in zip(cols, cols[1:] + [None]):
            if y is None or y - x > 1:
                spans.append(f"{a}" if a == x else f"{a}–{x}")
                if y is not None:
                    a = y
        rows.append(f"行{r} 列{'、'.join(spans)}")
    if rows:
        prefix = "踩过：" if compact else "你脚踩过的地方（几条命加起来）："
        out.append(prefix + "；".join(rows))
    return "\n".join(out)


def news_text(items, who):
    out = []
    for e in items:
        out.append(e.get(who) or e.get("all", "") if isinstance(e, dict) else e)
    return "\n".join(x for x in out if x)


def plan_text(g, who):
    me = g.people[who]
    if not me.plan:
        return "（还没想好）"
    ago = (g.st.t - me.plan_t) * 0.2
    when = "刚刚按这一刻的局面想的" if ago < 0.1 else f"这是基于 {ago:.1f} 秒前那一刻的局面想的，现在局面可能已经变了"
    return f"{me.plan}（{when}）"


def gadget_lines(g, who):
    return "\n".join(f"{when_text(e['when'])}：{e['what']}" for e in g.people[who].gadget_log)


def _cell(v):
    return int(math.floor(v + 0.5))


def _compact_gadgets(st):
    """单行紧凑机关简况（给 turn_digest 存对话历史用，只说事实）。"""
    out = []
    for i, lv in enumerate(st.levers):
        out.append(f"{eyes.lever_label(st, i)}→{'右' if lv['lean'] > 0 else '左'}")
    for bt in st.buttons:
        out.append(f"按钮({_cell(bt['x'])},{_cell(bt['y'])}){'压着' if bt['down'] else '未压'}")
    for i, pl in enumerate(st.platforms):
        x, y = pl["body"].position
        d, _rem = eyes.plat_heading(pl)
        lo, hi = _cell(x - pl["hw"] + 0.5), _cell(x + pl["hw"] - 0.5)
        out.append(f"{eyes.plat_label(st, i)}({lo}–{hi},行{_cell(y)}){f'往{d}' if d else '停'}")
    for pl in st.pulleys:
        a, b = pl["sides"]
        out.append(f"滑轮({eyes.hang_name(a)} / {eyes.hang_name(b)})")
    return "；".join(out)


# ---------- 给脑子的 ----------
def build_system(g, who):
    """跨回合字节级不变的系统提示词：人设 + 静态地形/开局全图 + 完整思考与说话规则。
    不含易变的 status 行；停顿回合的 PAUSE_DREAM_ROUNDS 放在每回合 user 提示里单独提醒。"""
    parts = []
    persona = (g.people[who].persona or "").strip()
    if persona:
        parts.append(persona)
    if hasattr(eyes, "topology"):
        topo = eyes.topology(g.st, who)
        if topo:
            parts.append(f"【神殿结构（一眼可见的地形与隔断）】\n{topo}")
    parts.append(
        "【神殿开局全图（静态地形参考；人物、平台、书与饭团的实时位置以每回合最新状态和附图为准）】\n"
        + legend(who) + "\n" + eyes.runs(g.st, who)
    )
    parts.append(brain_if(DREAM_ROUNDS))
    return "\n\n".join(parts)


def brain_context(g, who, delta=False):
    st, me, o = g.st, g.people[who], OTHER[who]
    parts = []
    if delta:
        parts.append(progress_text(g, who))
    else:
        if hasattr(eyes, "topology"):          # 先对齐 2D 连通拓扑（一眼可见的地形与隔断），再看整张图
            topo = eyes.topology(st, who)
            if topo:
                parts.append(f"【神殿结构（一眼可见的地形与隔断）】\n{topo}")
        parts.append(f"【整座神殿】（附图是同一个样子，标着“你”的是你）\n{whole_map(g, who)}")
    wt = g.world.wall_text()
    if wt:
        parts.append(("【墙上的字】\n" if delta else "【墙上的字】（你们俩都看得见）\n") + wt)
    parts += [f"【你身边】\n{eyes.around(st, who)}",
              f"【什么在动】\n{eyes.motion(st, who) or '（都没在动）'}",
              f"【机关】\n{eyes.gadgets(st, who) or '（没有机关）'}"]
    gl = gadget_lines(g, who)
    if delta:
        if gl:
            parts.append("【你见过的机关反应】\n" + gl)
        parts.append("【你做过的事】\n" + deeds_text(g, who, compact=True))
    else:
        parts.append("【你见过的机关反应】（你自己看到的，几条命加起来，最近的在最下面）\n"
                     + (gl or "（还没见过机关动）"))
        parts.append("【你做过的事】（几条命加起来，最近的在最下面；同样的地方做同样的事、结果也一样，并成一条）\n"
                     + deeds_text(g, who))
    seen = news_text(me.seen, who)
    if seen:
        parts.append("【上个念头以来发生的事】\n" + seen)
    rec = recent(g, o, max(me.last_think, st.t - 50))
    if rec:
        head = f"【{SEEN[o]}在干嘛】" if delta else f"【{SEEN[o]}在干嘛】（你看得见的）"
        parts.append(f"{head}\n{SEEN[o]}{rec}")
    h = heard(g, who)
    if h:
        parts.append("【听到的】\n" + h)
    if me.why:
        if delta:
            parts.append(f"【这回为什么想】\n{me.why}（时间停着，你说的话她马上听到；"
                         f"这回最多可在脑子里想 {PAUSE_DREAM_ROUNDS} 回）")
        else:
            parts.append(f"【这回为什么想】\n{me.why}（时间停着：这一下不占游戏时间，你说的话她马上听到）")
    parts.append(f"【你原来的打算】\n{plan_text(g, who)}"
                 + (f"\n（你上回写的心情：{me.mood}）" if me.mood else ""))
    parts.append(f"【你的思考板】\n{me.board or '（空）'}")
    parts.append(f"【你的身体】\n{body_text(g, who)}")
    parts.append(_try_section(g, who))
    if me.imagined:
        note = "【注意：以下只是你在脑子里假设的推演，现实世界并未执行！你此刻真身仍在下方【眼下这一刻】的位置】"
        parts.append("【你上个念头最后想的】（在脑子里照你想的过了一遍）\n" + note + "\n"
                     + "\n\n".join(me.imagined) + "\n" + note)
    parts.append(now_text(g, who))             # 动笔前最后一眼：眼下的硬事实，在旧打算、旧思考板之后
    if delta:
        parts.append(f"请只回一个 JSON（字段：plan / steps / board / say / mood / imagine / again；"
                     f"steps 写上方【试一下】里的编号，最多 {MAX_STEPS} 个）。")
    else:
        parts.append(brain_if(PAUSE_DREAM_ROUNDS if me.why else DREAM_ROUNDS))
    return "\n\n".join(parts)


def now_text(g, who, include_gadgets=False):
    """【眼下这一刻】：两人精确位置、刚回入口、她刚说完的话、待了多久。只说事实，不给建议。"""
    st, me, o = g.st, g.people[who], OTHER[who]

    def at(w, name):
        p = st.p[w]
        return f"{name}现在在：列 {p['x']:.1f} 行 {p['y']:.1f}（{'站在地上' if p['ground'] else '在空中'}）"
    out = [at(who, "你") + "；" + at(o, SEEN[o])]
    if include_gadgets:
        gd = eyes.gadgets(st, who)
        if gd:
            out.append("机关现状：" + "；".join(gd.splitlines()))
    if "回到了入口" in me.why:
        out.append("刚刚回到了入口：所有机关和两个人都已回到开局位置，思考板里上一条命的半途位置不再算数。")
    said = [r for r in g.rec.talk if r["who"] == o and r["say"] and r.get("beat", 0) >= g.life_beat and heard_yet(g, r)]
    if said:
        out.append(f"{SEEN[o]}最近说完的一句：「{said[-1]['say']}」（{heard_ago(g, said[-1]):.1f} 秒前说完）")
    stay, jumps = me.lingering()
    if stay >= 4:
        out.append(f"你在这一带已经待了 {stay:.0f} 秒（起跳 {jumps} 次）。")
    return "【眼下这一刻】\n" + "\n".join(out)


def turn_digest(g, who, t0):
    """当前回合的极简纯文本摘要（约 150–400 字），供连续对话历史留存；不含旧菜单编号和长图。"""
    st, me, o = g.st, g.people[who], OTHER[who]
    p, q = st.p[who], st.p[o]
    gm, tot = st.gems, st.gems_total()
    lines = [
        f"[第 {t0} 拍 / {st.seconds():.1f}s] "
        f"你在 列{p['x']:.1f} 行{p['y']:.1f}（{'地' if p['ground'] else '空'}，{me.cur.name}），"
        f"{SEEN[o]}在 列{q['x']:.1f} 行{q['y']:.1f}（{'地' if q['ground'] else '空'}）；"
        f"{eyes.ITEM[who]} {gm[who]}/{tot[who]}，{eyes.ITEM[o]} {gm[o]}/{tot[o]}"
    ]
    gd = _compact_gadgets(st)
    if gd:
        lines.append("机关：" + gd)
    events = []
    if me.why:
        events.append(me.why)
    seen = news_text(me.seen, who)
    if me.wake_reasons and "这个念头是因为" not in seen:
        events.append("触发：" + "、".join(me.wake_reasons))
    if seen:
        events.append("；".join(ln.strip() for ln in seen.splitlines() if ln.strip()))
    if events:
        ev_text = "；".join(events)
        if len(ev_text) > 180:
            ev_text = ev_text[:177] + "…"
        lines.append("动态：" + ev_text)
    now = g.rec.now()
    since = min(me.last_think, now - HEAR_BEATS)
    talks = [
        f"{SEEN[o]}：「{r['say']}」"
        for r in g.rec.talk
        if r["who"] == o and r["say"] and heard_yet(g, r)
        and r.get("beat", 0) >= g.life_beat and r.get("end", r.get("t", 0)) >= since
    ][-3:]
    if talks:
        lines.append("听到：" + "；".join(talks))
    return "\n".join(lines)


def prepare(g, who, delta=False, system_cache=None):
    """在主线程里把要给模型看的东西拍下来（局面会接着变，提示必须是“这一刻”的）。"""
    system = (system_cache or build_system(g, who)) if delta else g.people[who].persona
    user = brain_context(g, who, delta=delta)
    image = g.rec.path(f"pic_t{g.st.t}_{who}.png")
    if not os.path.exists(image):
        eyes.picture(g.st, who, image, texts=g.world.wall())
    return system, user, image
