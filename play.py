"""harness：Claude 和大肥鱼本人就在神殿里。每人一个脑子（模型）、一个身体（不调模型）。这个文件是调度器：每拍推一下。

分工：所有判断都在脑子里，身体只照做和报事实。
  - 脑子：事件驱动，有事才想（should_think）：动作做完了/出意外/守候结束、收到对方的话、机关状态变了、
        被唤醒的守候、身体站着没事做超过 IDLE_THINK_BEATS（2 秒）、或者太久（MAX_SILENT_BEATS）没想了。开始想时拍下当时的局面，THINK_DELAY 拍（0.4 秒）后结论生效：
        打算、点名的下几步（从菜单里挑，最多 MAX_STEPS 个）、思考板、要说的话、心情、要不要按重来。
        想的时候局面变了（拉杆倒了、人挪远了），按旧局面定的盲走盲跳不硬按（stale guard），让她马上基于现在重想。
        墙上时钟：模型调用在后台跑，生效那一拍才取结果，游戏等它。
  - 身体（macro.py 执行器 + foresee.py 找路、手感）：
        照脑子点的步子一个个做；排着的都做完了就站着不动。
        “去哪儿”自己找路；路上和想的不一样（她撞了、平台走了），当拍从当下重找；暂时去不了就原地等，能去了马上去。
        走、跳、停、等照字面按。出了意外，手指照原样再按 1 拍（0.2 秒反应）才换下一步。
        要做的那一步现在做下去会死（点的时候不会）：不做，报给脑子。
        报事实：菜单里每个动作做下去会怎样（3 秒手感）；走法都试完了时，哪些地方到得了、哪些到不了。
  - 嘴：边玩边说出口的话。说出口 SPEAK_DELAY 拍（0.4 秒）后对方听到，并唤醒她的脑子（不再按字数锁嘴）。
        太长（SAY_CHARS）在标点处截，并告诉说话的人。
  - 停下来想：进门、死了、按了重来，时间停住，两人各想两回；第一回并行说话，第二回听完对方第一回的话后定自己的步子，不要求互相批准或达成一致。
  - 记忆：思考板（≤12 行，只有脑子写）、机关见闻、做过的事（同样的并成一条），都跨命记着。

各块在哪：
  person.py   一个人身上的全部状态，回到入口时清什么也由她自己定
  world.py    真局面 + 影子局面 + 墙上的字 + “这一拍发生了什么”的如实描述
  prompts.py  给脑子看的文字（只读，不改状态；这里不写攻略）
  models.py   调模型（线程只做网络请求）
  records.py  一局的全部记录
  play.py     调度器：每拍谁该想、身体做什么、按什么键

用法
  python play.py --mock                 不调模型，按录好的通关键表走一遍（脑子照样在转，给假回话）
  python play.py --mock-death           不调模型，Claude 一直往右走，验证死亡流程
  python play.py --max-beats 300        真跑
"""
import argparse
import copy
import inspect
import json
import os
import sys

import foresee
import imagine
import macro as mc
import prompts
from common import (BOARD_LINES, DEEDS_LOG, FIX_MAX, GADGET_LOG, HERE, HISTORY_TURNS, IDLE_THINK_BEATS, MAX_SILENT_BEATS, MAX_STEPS, MIN_THINK_GAP,
                    NAME, OTHER, PERSONA, RETRY_BEATS, SAY_CHARS, SEEN, SPEAK_DELAY, THINK_DELAY, WHO, move_str, read)
from models import MODEL, PAUSE_DREAM_ROUNDS, Models, http_json, openrouter_key, parse_json  # noqa: F401（tools/ 里从这里取）
from person import Person
from prompts import legend  # noqa: F401（tools/read_test.py 从这里取）
from records import Records, rows
from world import World

REACT = foresee.REACT     # 出了意外，手指照原样再按这么多拍才换下一步
DEATH = "，死（"          # 手感里“会死”的写法（foresee.run_macro）
URGENT = "原地等下去会死"  # 这个唤醒原因不受 MIN_THINK_GAP 限制


def cut_say(text):
    """超过 SAY_CHARS 的话，在最后一个标点处截（没有标点才硬截），不留半句。"""
    if len(text) <= SAY_CHARS:
        return text
    head = text[:SAY_CHARS]
    i = max(head.rfind(c) for c in "，。！？、,.!?；;… ")
    return head[:i + 1] if i >= SAY_CHARS // 2 else head


class Run:
    def __init__(self, level, out, mock=None, autopilot=None):
        self.level = level
        self.mock = mock
        self.autopilot = autopilot            # 自测：{who: [每拍的按键]}，照着按，不管身体
        self.rec = Records(out)
        self.dir = self.rec.dir
        self.world = World(level)
        self.models = Models(mock, self.rec.path("prompts.jsonl"), lambda text="": self.emit(text))
        self.models.run = self
        self.people = {w: Person(w, read(os.path.join(HERE, PERSONA[w])), self.st.p[w]) for w in WHO}
        self.deaths = self.retries = self.pauses = 0
        self.life_beat = 0                              # 这条命从第几拍开始（回入口时更新；旧命的话不跨命听）
        self.news = []                                # 上一拍发生的事
        self.wall_seen = set()
        for w in WHO:
            self.rec.write_board(w, "")

    @property
    def st(self):
        return self.world.st

    def emit(self, text=""):
        self.rec.emit(text)

    def foresight(self, who):
        """手感菜单（这一拍只算一次）。"""
        return self.world.foresight(who, self.people[who].cur, self.people[OTHER[who]].cur)

    def life(self):
        return self.deaths + self.retries + 1

    # ---------- 嘴、思考板 ----------
    def mouth_free(self, who):
        return self.people[who].mouth_until <= self.rec.now()

    def say(self, who, text, paused=False):
        """说出口：SPEAK_DELAY 拍（0.4 秒）后对方听到（end 拍），不再按字数锁嘴。停下来想时（paused）说的话马上听到。"""
        start = self.rec.now()
        end = start if paused else start + SPEAK_DELAY
        self.rec.add_talk({"t": self.st.t, "beat": start, "end": end, "who": who, "say": text, "by": "brain",
                           **({"paused": True} if paused else {})})
        if not paused:
            self.people[who].mouth_until = end

    def set_board(self, who, text):
        lines = [ln for ln in str(text).splitlines() if ln.strip()]
        me = self.people[who]
        me.board = "\n".join(lines[-BOARD_LINES:])
        self.rec.write_board(who, me.board + "\n")

    def flush(self):
        self.rec.flush([self.people[w].open_macro for w in WHO], self.models.calls)

    # ---------- 记忆：同样的事并成一条 ----------
    @staticmethod
    def remember(log, what, when, cap):
        e = next((e for e in log if e["what"] == what), None)
        if e:                          # 同样的事又见了一次：并成一条，挪到最下面
            log.remove(e)
        else:
            e = {"what": what, "when": []}
        e["when"].append(when)
        return (log + [e])[-cap:]

    def log_gadgets(self):
        """机关见闻：这一拍机关怎么动的（同一拍的写在一行）。跨命保留。只记看到的，不写哪个连着哪个。"""
        now = self.world.gadget_now
        if not now:
            return
        when = (self.life(), round(self.st.seconds(), 1))          # 本命秒，和“进来 N 秒”同一个口径
        for w in WHO:
            what = " ".join(x.get(w, "") if isinstance(x, dict) else x for x in now)
            self.people[w].gadget_log = self.remember(self.people[w].gadget_log, what, when, GADGET_LOG)

    # ---------- 脑子：事件驱动，有事才想 ----------
    def lever_snap(self):
        """各拉杆现在倒向哪边（想的时候拉杆变过没有，就看这个）。"""
        return tuple(lv.get("lean") for lv in self.st.levers)

    def fresh_words(self, who):
        """对方说完（对方听到了）、她还没处理过的最新一句在 rec.talk 里的下标；没有 -1。"""
        me, other = self.people[who], OTHER[who]
        talk = self.rec.talk
        for i in range(len(talk) - 1, me.last_heard_id, -1):
            r = talk[i]
            if r["who"] == other and r["say"] and prompts.heard_yet(self, r) and r.get("beat", 0) >= self.life_beat:
                return i
        return -1

    def mark_heard(self, who):
        """这个念头的提示里已经带上了对方说完的话：不再因为它们唤醒。"""
        me = self.people[who]
        me.last_heard_id = max(me.last_heard_id, self.fresh_words(who))

    @staticmethod
    def add_wake(me, reason):
        if reason not in me.wake_reasons:
            me.wake_reasons.append(reason)

    def sense(self, who):
        """这一拍之后，有没有真事发生：收到了对方的话、机关动了。有就记进唤醒原因，
        并叫醒正在守候的动作（macro.WaitUntil 的 wake 接口；没有这个接口的动作不管）。"""
        me, o = self.people[who], OTHER[who]
        cur = me.cur
        wakeable = hasattr(cur, "wake") and cur.done is None
        i = self.fresh_words(who)
        if i > me.last_heard_id:
            me.last_heard_id = i
            self.add_wake(me, f"收到了{SEEN[o]}的话")
            if wakeable and getattr(cur, "kind", "any") in ("any", "speak"):
                why = f"听到{SEEN[o]}说话"
                if cur.wake(why):
                    self.close_macro(who, why)
                    self.add_wake(me, f"守候时听到{SEEN[o]}说话")
        if self.world.gadget_now:
            self.add_wake(me, "机关状态变了")
            if wakeable and getattr(cur, "kind", "any") in ("any", "platform"):
                why = "机关或平台状态变了"
                if cur.wake(why):
                    self.close_macro(who, why)

    def should_think(self, who):
        """现在该不该开一个新念头。正在想的不在这里管（think_apply 到点才生效）。
        只有真事才想：唤醒原因（动作做完/意外/守候结束/收到她的话/机关变了/站着没事做）、身体空闲了、太久没想了。
        “站着没事做”：身体在“站着不动”、没排步子，距上个念头 IDLE_THINK_BEATS 拍（2 秒）；守候和“站着等 N 秒”不算。
        两个念头之间至少隔 MIN_THINK_GAP 拍；“去哪儿”正顺利赶路时更不打扰；只是听到她的话，至少隔 IDLE_THINK_BEATS 拍。"""
        me = self.people[who]
        if me.thinking is not None:
            return False
        cur, t = me.cur, self.st.t
        smooth = isinstance(cur, mc.GoTo) and cur.done is None and not cur.waiting
        since = t - me.last_think
        gap = 1 if URGENT in me.wake_reasons else MIN_THINK_GAP * 2 if smooth else MIN_THINK_GAP
        if since < gap:
            return False
        if me.wake_reasons:
            # 只是听到了她的话（含守候中被她的话叫醒）：至少隔 IDLE_THINK_BEATS（2 秒）才为它想，别的分支也不看——
            # 两人句句都说话时（run_20261130_015816 44 个念头 44 个带话）会互相叫醒，每 1 秒各想一次，
            # 比旧版“一直在想、2 秒一个念头”还多一倍调用；两人都在守候时也一样（审查复现：300 拍每人 60 个念头）。
            heard_only = all(r.startswith(("收到了", "守候时听到")) for r in me.wake_reasons)
            if heard_only and since < IDLE_THINK_BEATS:
                return False
            return True
        if cur.done is not None and not me.steps:          # 身体空闲了
            self.add_wake(me, "动作做完了")
            return True
        if isinstance(cur, mc.Wait) and cur.n is None and cur.done is None and not me.steps \
                and since >= IDLE_THINK_BEATS:             # 站着没事做（不含她自己选的守候、站着等 N 秒）
            self.add_wake(me, "站着没事做")
            return True
        if since >= MAX_SILENT_BEATS and not smooth:       # 兜底心率
            self.add_wake(me, "好一阵没想了")
            return True
        return False

    def _prepare_prompt(self, who):
        """生成本轮 (system, user, image)：优先复用缓存的静态系统提示词，并在 prompts.prepare 支持时启用 delta 模式。"""
        me = self.people[who]
        if not me.system_prompt and hasattr(prompts, "build_system"):
            me.system_prompt = prompts.build_system(self, who)
        try:
            params = inspect.signature(prompts.prepare).parameters
        except (TypeError, ValueError):
            params = {}
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        kwargs = {}
        if has_varkw or "delta" in params:
            kwargs["delta"] = True
        if has_varkw or "system_cache" in params:
            kwargs["system_cache"] = me.system_prompt or None
        return prompts.prepare(self, who, **kwargs)

    def _turn_digest(self, who, t0):
        """主线程生成本轮存入对话历史的紧凑纯文本摘要（不含旧菜单编号）。"""
        if hasattr(prompts, "turn_digest"):
            return prompts.turn_digest(self, who, t0)
        me = self.people[who]
        p = self.st.p[who]
        o = OTHER[who]
        po = self.st.p[o]
        parts = [f"第{self.life()}命 t={t0}（{self.st.seconds():.1f}s）",
                 f"你@列{p['x']:.1f}行{p['y']:.1f}（{'地上' if p['ground'] else '空中'}）",
                 f"{SEEN[o]}@列{po['x']:.1f}行{po['y']:.1f}"]
        if me.why:
            parts.append(f"原因：{me.why}")
        elif me.wake_reasons:
            parts.append("触发：" + "、".join(me.wake_reasons))
        h = prompts.heard(self, who)
        if h:
            parts.append("听到：" + " / ".join(h.splitlines()))
        seen = prompts.news_text(me.seen, who)
        if seen:
            parts.append("见闻：" + "；".join(seen.splitlines()[:4]))
        return " | ".join(parts)

    @staticmethod
    def _brief_dream(x):
        q = imagine.text_of(x.get("q", ""))[:80]
        a_lines = [ln.strip() for ln in str(x.get("a", "")).splitlines() if ln.strip()]
        tail = "；".join(a_lines[-2:]) if a_lines else ""
        return f"{q} => {tail[:120]}"

    def start_thought(self, who):
        me = self.people[who]
        if me.say_cut_note:
            me.seen.append(me.say_cut_note)
            me.say_cut_note = ""
        if me.wake_reasons:
            me.seen.append("这个念头是因为：" + "、".join(me.wake_reasons) + " 才想的")
        prompt = self._prepare_prompt(who)
        digest = self._turn_digest(who, self.st.t)
        hist = list(me.history)
        self.see_menu(who)
        me.seen = []
        me.imagined = []                      # 想一想的答案看过一次了
        me.wake_reasons = []                  # 这些原因这个念头都看到了
        self.mark_heard(who)
        me.last_think = self.st.t
        me.last_lever_snap = self.lever_snap()
        fut = self.models.submit(who, "brain", prompt, self.st.t, dream=self.dreamer(who), history=hist)
        p = self.st.p[who]
        me.thinking = (fut, self.st.t, self.st.t + THINK_DELAY, (p["x"], p["y"]), me.last_lever_snap, digest)

    def dreamer(self, who):
        """想一想：在这个念头开始那一刻的局面里过一遍她想的（imagine.answer），结果在同一个念头里就告诉她。
        模型在后台线程里想，真局面接着走，所以这里拍下这一刻（这条命的按键 + 两人手上的动作），
        要想的时候在线程里另起一个影子从头重放到这一刻（和真局面一模一样：内核确定性），不碰真局面和身体的影子。
        起因：原来想一想的答案下个念头才看到，身体已经照同一个念头点的步子做下去了——run_20261127_134348 第 374 拍
        小克推演“往左跳、去行 21、往右跳”，答案说第 3 跳掉进坑，答案到的时候她已经跳进去了。"""
        life = list(self.world.seer.life)
        curs = copy.deepcopy({w: self.people[w].cur for w in WHO})
        level, box = self.level, {}

        def dream(v):
            qs = imagine.questions(v)
            if not qs:
                return []
            if "seer" not in box:
                sr = foresee.Seer.__new__(foresee.Seer)
                sr.level, sr.plans, sr.wholes, sr.life = level, {}, {}, life
                sr.g = foresee.fork(level, life)
                box["seer"] = sr
            sr = box["seer"]
            return [(q, imagine.answer(sr, sr.g, who, q, copy.deepcopy(curs))) for q in qs]
        return dream

    def see_menu(self, who):
        """记下脑子这回看到的菜单（编号 -> 哪个动作、当时的手感），她点的编号按这个认。"""
        self.people[who].menu_seen = {i: (mc.key_of(m), n, r) for i, (n, m, r) in enumerate(self.foresight(who), 1)}

    def take_steps(self, who, a):
        """回话里点的编号（或者动作的名字）-> 下几步 [(key, 名字, 手感)]（最多 MAX_STEPS 个）。
        认不出的编号/名字不再悄悄丢掉：记一条给她下个念头看。"""
        me = self.people[who]
        seen = me.menu_seen
        by_name = {n: v for v in seen.values() for n in [v[1]]}
        out, lost = [], []
        if not a.get("bad") and isinstance(a.get("steps"), (list, tuple)):
            raw = list(a["steps"])
            for x in raw[:MAX_STEPS]:
                if isinstance(x, str) and x in by_name:
                    out.append(by_name[x])
                    continue
                try:
                    out.append(seen[int(x)])
                except (TypeError, ValueError, KeyError):
                    lost.append(str(x)[:30])
            if lost:
                me.seen.append("你点的步子里有 " + "、".join(f"「{x}」" for x in lost)
                               + " 不在你当时的【试一下】里，身体没接（要写那份菜单里的编号或名字）。")
            if len(raw) > MAX_STEPS:
                me.seen.append(f"你一次点了 {len(raw)} 步，身体最多接 {MAX_STEPS} 步，后面的没接。")
        return out

    def passive_step(self, who, step):
        """这一步是不是“去哪儿 / 站着等 / 守候”：这类步子不是按旧位置盲走盲跳，局面变了也能照做。"""
        key, name, _r = step
        if key and key[0] == "go":
            return True
        if name.startswith("站着") or "守候" in name or name.startswith("等"):
            return True
        m = next((m for _n, m, _r in self.foresight(who) if mc.key_of(m) == key), None)
        return isinstance(m, (mc.GoTo, mc.Wait)) or type(m).__name__ == "WaitUntil"

    def apply_thought(self, who, a, t0, paused=False, pos0=None, lever0=None, digest=None):
        """念头想完了：打算、步子、思考板、心情生效，要说的话交给嘴。
        pos0 / lever0：念头开始时人在哪儿 (列, 行)、各拉杆倒向哪边。
        stale guard：想的这段时间里局面变了，按旧局面定的盲走盲跳不硬按——
          ① 人已经掉到下面的楼层（往下超过 2.5 行）；② 拉杆被人动过。
        丢掉的写进她下个念头的“发生的事”，并马上叫醒她基于现在重想。"""
        me = self.people[who]
        steps = self.take_steps(who, a)
        dropped = []
        p = self.st.p[who]
        continuing = me.cur.done is None and bool(steps) and steps[0][0] == mc.key_of(me.cur)
        on_plat = prompts.eyes._plat_at(self.st, round(p["x"]), round(p["y"] + 1))
        if (not paused and pos0 is not None and steps and not continuing and not on_plat
                and p["y"] - pos0[1] > 2.5):         # 行号往下变大：只管掉下去，往上爬是正事
            dropped, steps = [n for _k, n, _r in steps], []
            me.steps = []
            if not (isinstance(me.cur, mc.GoTo) and me.cur.done is None and not me.cur.waiting):
                me.switch = True                           # 手上没在正常赶路，下一拍就停稳
            me.seen.append(f"你上个念头点的步子是按 行 {pos0[1]:.0f} 定的，这会儿你已经到了 行 "
                           f"{p['y']:.0f}，身体没照旧步子硬按。")
            self.add_wake(me, "想的时候人掉下去了")
        elif not paused and steps and not continuing and not self.passive_step(who, steps[0]):
            # 只看拉杆。原来还看“人挪了 2 格以上”，可念头只隔 0.4 秒，挪的多半是她自己正跑着、跳着
            # （全速 2 拍就 2.7–3 格）：跑着点“原地起跳”几乎必被丢一次（审查复现）。挪动不算局面变了。
            lever_changed = lever0 is not None and lever0 != self.lever_snap()
            if lever_changed and me.stale_streak < 1:   # 连着丢过一次就放行，防来回丢、狂调模型
                dropped, steps = [n for _k, n, _r in steps], []
                me.steps = []
                me.seen.append(f"你上个念头点的步子（{'、'.join(dropped)}）是按想之前的局面定的，拉杆在你想的时候被动过，"
                               "身体没照旧步子硬做；这回基于现在重想。")
                self.add_wake(me, "想的时候局面变了")
        me.stale_streak = me.stale_streak + 1 if dropped and not paused else 0
        said_text = ""
        if not a.get("bad"):
            me.set_plan(a.get("plan"), t0)           # 打算是基于 t0 那一刻的局面想的（prompts.plan_text 如实写）
            if a.get("mood"):
                me.mood = str(a["mood"])[:30]
            if a.get("again") is True:
                me.want_again = True
            if a.get("board") is not None and str(a.get("board")).strip():
                self.set_board(who, a["board"])
            if a.get("say"):
                raw = str(a["say"])
                text = cut_say(raw)
                said_text = text
                if text != raw:
                    me.say_cut_note = f"你刚才想说的话太长（超过 {SAY_CHARS} 字），只说出了前半句：「{text}」"
                if paused:
                    self.say(who, text, paused=True)
                else:
                    if me.to_say:                            # 上一句还没说出口就被顶掉：如实告诉她
                        me.seen.append(f"你上一句想说的「{me.to_say}」还没说出口，被新的顶掉了。")
                    me.to_say = text
        if steps:
            if me.cur.done is None and steps[0][0] == mc.key_of(me.cur):
                me.steps, me.switch = steps[1:], False      # 身体正做着的就是它：接着做
            else:
                me.steps, me.switch = steps, True
        dreamed = a.get("dreamed") or []                                 # 这个念头里已经想过、看过结果的
        if not a.get("bad") and digest:
            rec_reply = {
                "plan": me.plan,
                "steps": [n for _k, n, _r in steps],
            }
            if dropped:
                rec_reply["dropped_steps"] = dropped
            if said_text:
                rec_reply["say"] = said_text
            if a.get("mood"):
                rec_reply["mood"] = str(a["mood"])[:30]
            if a.get("again") is True:
                rec_reply["again"] = True
            if dreamed:
                rec_reply["dreamed"] = [self._brief_dream(x) for x in dreamed]
            me.remember_turn(digest, json.dumps(rec_reply, ensure_ascii=False), HISTORY_TURNS)
        qs = [] if a.get("bad") else imagine.questions(a.get("imagine"))   # 最后一回还写了的：下个念头告诉她
        curs = {w: self.people[w].cur for w in WHO}
        me.imagined = []
        for q in qs:
            try:
                me.imagined.append(self.world.imagine(who, q, curs))
            except Exception as e:
                self.emit(f"  想一想出错 {who} {type(e).__name__}: {e}")
                me.imagined.append(f"你想：{imagine.text_of(q)}\n想一想这回出错了，没算出来。")
        self.rec.thoughts.append({"who": who, "t0": t0, "t1": self.st.t, "plan": me.plan,
                                  "steps": [n for _k, n, _r in steps], "why": me.why,
                                  "board": me.board, "say": a.get("say"), "mood": a.get("mood"),
                                  "again": a.get("again") is True, "bad": bool(a.get("bad")),
                                  **({"dropped_steps": dropped} if dropped else {}),
                                  **({"dreamed": dreamed} if dreamed else {}),
                                  **({"imagine": [{"q": q, "a": x} for q, x in zip(qs, me.imagined)]} if qs else {})})
        me.why = ""
        self.emit(f"  💭 {NAME[who]}（t{t0}→{self.st.t}）打算：{me.plan[:80]}")
        for x in dreamed:
            self.emit(imagine.emit_line(who, x["q"]) + f"（第 {x['round']} 回，看完再定的）")
        for q in qs:
            self.emit(imagine.emit_line(who, q))

    def think_apply(self):
        """到点的念头生效（想的时候世界接着走，所以这里才取结果；游戏等它）。"""
        for w in WHO:
            me = self.people[w]
            if me.thinking and self.st.t >= me.thinking[2]:
                fut, t0, _due, pos0, lever0, digest = me.thinking
                me.thinking = None
                self.apply_thought(w, fut.result(), t0, pos0=pos0, lever0=lever0, digest=digest)

    def think_start(self):
        """一拍跑完以后：谁有真事该想，就开一个念头。（放在这一拍的身体动作之后：
        停下来想刚给了步子的人，身体先动起来，不会同一拍又被叫去想一模一样的。）"""
        for w in WHO:
            self.sense(w)
        for w in WHO:
            if self.should_think(w):
                self.start_thought(w)

    PAUSE_ROUNDS = 2                       # 停下来想几回：第 2 回听得到对方第 1 回说的话，步子以第 2 回为准

    def pause(self, why):
        """停下来想：进门、死了、按了重来。时间停住，两人各想两回：第 1 回并行各想一次（说的话马上听到），
        第 2 回在听到对方第 1 回的话以后再想一次，步子以第 2 回为准（第 2 回没写步子就接着做第 1 回排的）。"""
        self.pauses += 1
        log = {"t": self.st.t, "why": why, "rounds": []}
        for rnd in range(self.PAUSE_ROUNDS):
            for w in WHO:
                me = self.people[w]
                me.drop_thought()
                base = why[w] if isinstance(why, dict) else why
                me.why = base if rnd == 0 else f"{base}；停下来的第 {rnd + 1} 回：上一回两人说的话都听到了，这回定的步子才算数"
            ps = {w: self._prepare_prompt(w) for w in WHO}
            digests = {w: self._turn_digest(w, self.st.t) for w in WHO}
            hists = {w: list(self.people[w].history) for w in WHO}
            for w in WHO:
                me = self.people[w]
                self.see_menu(w)
                me.seen = []
                me.imagined = []
                me.last_think = self.st.t
                me.wake_reasons = []
                me.stale_streak = 0
                me.last_lever_snap = self.lever_snap()
                self.mark_heard(w)                 # 她们这回看到的话到此为止；停着时彼此说的新话会唤醒对方
            fs = {w: self.models.submit(w, "brain", ps[w], self.st.t, dream=self.dreamer(w),
                                        dream_rounds=PAUSE_DREAM_ROUNDS, history=hists[w]) for w in WHO}
            acts = {w: f.result() for w, f in fs.items()}
            rec = {w: {k: acts[w].get(k) for k in ("say", "plan", "board", "bad")} for w in WHO}
            for w in WHO:
                self.apply_thought(w, acts[w], self.st.t, paused=True, digest=digests[w])
                rec[w]["steps"] = [n for _k, n, _r in self.people[w].steps]
                self.emit(f"    {NAME[w]}（第 {rnd + 1} 回）：{acts[w].get('say', '')}")
            log["rounds"].append(rec)
            if self.models.fatal:
                break
        self.rec.pauses.append(log)
        self.emit("  ▶ 接着走")

    # ---------- 身体：照步子做 ----------
    def close_macro(self, who, end):
        """一个动作结束了：记进 macros.jsonl，也记进她自己的“做过的事”（同样的地方、同样的事、同样的结果并成一条）。"""
        me = self.people[who]
        m = me.open_macro
        if not m:
            return
        m["end"], m["t1"] = end, self.st.t
        self.rec.macros.append(m)
        me.open_macro = None
        what = f"在 列 {m['at'][0]} 行 {m['at'][1]} {m['name']} → {end}"
        # 第几条命、本命第几秒（和“进来 N 秒”同一个口径；回入口时调用方要先关动作、再数新命）
        me.deeds = self.remember(me.deeds, what, (self.life(), m.get("s0", round(m["t0"] * 0.2, 1))), DEEDS_LOG)

    def begin(self, who, m, why):
        me = self.people[who]
        if me.open_macro:
            self.close_macro(who, f"没做完就换了（{why}）")
        p = self.st.p[who]
        me.cur = m
        me.open_macro = {"who": who, "t0": self.st.t, "name": m.name, "why": why,
                         "s0": round(self.st.seconds(), 1), "at": [round(p["x"]), round(p["y"])]}

    def next_step(self, who):
        """手上的做完了（或者脑子刚点了新的）：照排着的步子拿下一个。菜单是这一拍的（“去哪儿”的走法从现在找）。
        返回这一拍要记的东西。"""
        me = self.people[who]
        p = self.st.p[who]
        out = {}
        switched = me.switch                  # 是不是因为脑子刚点了新的才进来
        menu = {mc.key_of(m): (n, m, r) for n, m, r in self.foresight(who)}
        cant = {mc.key_of(m): m for m in self.world.cant.get(who) or []}
        while me.steps:
            key, name, seen_r = me.steps[0]
            if key in menu:
                n, m, r = menu[key]
                me.steps.pop(0)
                if not isinstance(m, mc.GoTo) and DEATH in r and DEATH not in seen_r:
                    me.seen.append(f"你点的「{n}」现在做下去会：{r}。身体没做。")
                    out.setdefault("skipped", []).append(n)
                    continue
                self.begin(who, m, "照你点的步子")
                me.switch = False
                out["start"] = n
                return out
            if not p["ground"]:               # 在半空：松手落地，落了地再看（菜单里只有空中按键）
                if me.cur.done is not None:
                    self.begin(who, mc.Air(None).start(p), "在半空，落了地再照你点的步子做")
                return out
            me.steps.pop(0)
            if key in cant:                   # 暂时去不了：原地等着，能去了马上去
                m = cant[key].wait_for().start(p)
                self.begin(who, m, "照你点的步子")
                me.switch = False
                me.seen.append(f"「{m.name}」身体现在想不出走法，原地等着，能去了马上去。")
                self.check_wait(who)
                out["start"] = m.name + "（等着）"
                return out
            out.setdefault("skipped", []).append(name)   # 已经到了 / 现在没这个动作（比如没在动就没有“停住”）
        if switched and me.cur.done is None and not out.get("skipped") and not p["ground"]:
            return out                        # 在半空、没有新步子（旧步子被丢了）：照旧落了地再停
        me.switch = False
        if me.cur.done is not None:           # 没有排着的：站着不动
            self.begin(who, mc.Wait(None).start(p), "没有排着的步子")
        elif switched:                        # 要换的步子一个都没做成：旧动作也停掉，别接着把人带下去
            self.begin(who, mc.Wait(None).start(p), "点的步子没做成")
        return out

    def check_wait(self, who):
        """身体转入原地等（去不了）：照站着不动会在 3 秒内死的话，如实报给脑子并马上叫醒她。"""
        me = self.people[who]
        r = self.world.stand(who, self.people[OTHER[who]].cur)
        if DEATH in r:
            me.seen.append(f"原地等下去会死（{r}）")
            self.add_wake(me, URGENT)

    def body_after(self, who):
        """这一拍跑完，身体看一眼手上的动作：做完了没有；走岔了就从当下重找路；去不了的隔几拍再试。"""
        me = self.people[who]
        c = me.cur
        other = self.people[OTHER[who]].cur
        end, refit, note = mc.advance(c, self.st.p[who], self.st, who,
                                      lambda goal: self.world.seer.replan(self.st, who, goal, other),
                                      self.st.t, RETRY_BEATS, FIX_MAX)
        if refit and me.open_macro:
            me.open_macro["refit"] = refit
        if note:
            me.seen.append(note)
            self.add_wake(me, "身体去不了在等")
            self.check_wait(who)
        if end:
            self.close_macro(who, end[0])
            me.react = REACT if end[1] else 0
            if end[1]:
                me.seen.append(f"身体做的「{c.name}」出了意外：{end[0]}")
            if me.thinking is None and not me.steps:       # 手上的做完了、又没排着的：该她拿主意了
                waiting = isinstance(c, mc.Wait) or type(c).__name__ == "WaitUntil"
                self.add_wake(me, "动作出了意外" if end[1] else ("守候结束" if waiting else "动作做完了"))

    # ---------- 一拍 ----------
    def tick(self):
        self.world.fs = {}                    # 先清掉上一拍的手感，这一拍看到的才是这一拍的
        self.think_apply()                    # 想完的念头生效（身体马上就按它点的步子做）
        P = self.people
        acts = {w: {} for w in WHO}
        for w in WHO:
            me = P[w]
            if me.react > 0:                  # 出了意外：手指照原样再按 1 拍
                me.react -= 1
            elif me.cur.done is not None or me.switch:     # 半空也能换成空中动作；地面动作 next_step 里等落地
                acts[w] = self.next_step(w)
                if (acts[w].get("skipped") and not acts[w].get("start") and not me.steps
                        and me.thinking is None):    # 点的步子一个都没做成（后面有一步开始做了的不算）
                    self.add_wake(me, "点的步子没做成")
            if me.to_say and self.mouth_free(w):
                self.say(w, me.to_say)
                acts[w]["said"], me.to_say = me.to_say, ""

        keys = {w: P[w].cur.keys(self.st.p[w]) for w in WHO}
        if self.autopilot:                    # 自测：照通关键表按
            t = self.st.t
            keys = {w: set(self.autopilot[w][t]) if t < len(self.autopilot[w]) else set() for w in WHO}
        rec = {"i": len(self.rec.beats) + 1, "t0": self.st.t, "deaths": self.deaths,
               **{w: {"move": move_str(keys[w]), "macro": P[w].cur.name, "say": acts[w].get("said", ""),
                      "plan": P[w].plan,
                      **({"start": acts[w]["start"]} if acts[w].get("start") else {}),
                      **({"skipped": acts[w]["skipped"]} if acts[w].get("skipped") else {})}
                  for w in WHO}}
        frames = []
        ev = self.world.beat(keys, frames)
        for w in WHO:
            P[w].hold = set(keys[w])
        self.rec.replay.append({"t": self.st.t, "fire": sorted(keys["fire"]), "water": sorted(keys["water"]),
                                "pos": {w: [self.st.p[w]["x"], self.st.p[w]["y"]] for w in WHO},
                                "frames": frames, "ev": ev})
        for w in WHO:
            self.body_after(w)
            p = self.st.p[w]
            P[w].track(p, keys[w], self.st.t)
            rec[w]["result"] = f"列{p['x']:.1f} 行{p['y']:.1f} 横速{p['vx']:+.1f}"
        rec["t1"] = self.st.t
        rec["events"] = [e["type"] for e in ev]
        self.rec.beats.append(rec)
        self.news = self.world.describe(ev, P)
        self.log_gadgets()
        shown = {t["text"] for t in self.world.wall()}
        new_wall = [f"墙上出现了字：{t}" for t in shown - self.wall_seen]
        self.wall_seen |= shown
        for w in WHO:
            P[w].seen += self.news + new_wall
        if self.st.t % 25 == 0:
            self.rec.progress.append({"t": self.st.t, **{w: round(P[w].best[0], 1) for w in WHO}})

        won = any(e["type"] == "win" for e in ev)
        if any(e["type"] == "death" for e in ev):
            for w in WHO:                     # 先把上一条命的动作记完（“回到入口了”记在上一条命），再数新命
                self.close_macro(w, "回到入口了")
            self.deaths += 1
            self.emit(f"\n  ☠ 死了，停一下 t={self.st.t}")
            self.restart()
            self.pause({w: "刚死了，两个人回到了入口：" + prompts.news_text(self.news, w).replace("\n", "；")
                        for w in WHO})
            return ev, won
        again = [w for w in WHO if P[w].want_again]
        if again and not won:                    # 有人决定回入口重来（原版按 P）
            for w in WHO:
                P[w].want_again = False
                self.close_macro(w, "回到入口了")      # 同上：先记完上一条命，再数新命
            self.retries += 1
            self.emit(f"  ↺ {NAME[again[0]]} 按了重来")
            self.restart()
            self.pause({w: ("你" if w == again[0] else SEEN[again[0]]) + "按了重来，两个人回到了入口" for w in WHO})
            return ev, won
        self.think_start()                    # 这一拍的事都发生完了：谁有真事该想，就开一个念头
        return ev, won

    def restart(self):
        """回到入口：关卡重新摆好；每个人清掉手上、眼前的事（记得的留着）；正在想的作废。"""
        t = self.st.t
        now = self.rec.now()
        cut = [r for r in self.rec.talk if r.get("end", 0) > now]
        for r in cut:                         # 还没说完的旧话：人已经回到入口，说不完了，对方也听不到
            r["cut"], r["end"] = True, now
        if cut:
            self.rec.rewrite_talk()
        self.life_beat = now
        self.world.new_life(t)
        self.rec.replay.append({"t": t, "reset": True})
        for w in WHO:
            self.close_macro(w, "回到入口了")
            self.people[w].new_life(self.st.p[w])
            self.people[w].drop_thought()

    # ---------- 接着跑：停下的一局，重放按键回到停下那一刻，接回记忆 ----------
    def resume(self, src):
        """内核是确定性的：照 replay.jsonl 每拍的按键重放（重来照样重来），就回到停下那一刻，逐拍核对位置。
        再接回说过的话、思考板、打算、动作和念头记录、调用记录。新目录里是整局（旧的 + 接着跑的）。"""
        P = self.people
        resets = nbeats = 0
        for r in rows(src, "replay.jsonl"):
            if r.get("reset"):
                self.life_beat = nbeats       # 这条命从第几拍开始（按记录里的拍数恢复）
                resets += 1                 # 回到入口：不是死的就是按了重来（机关见闻按这个算第几条命）
                self.retries = resets - self.deaths
                self.world.new_life(r["t"])
                for w in WHO:
                    P[w].last_ground = (None, None)
                self.rec.replay.append(r)
                continue
            nbeats += 1
            keys = {w: set(r[w]) for w in WHO}
            ev = self.world.beat(keys)
            for w in WHO:
                P[w].hold = keys[w]
                P[w].track(self.st.p[w], keys[w], self.st.t)
                x, y = r["pos"][w]
                if abs(self.st.p[w]["x"] - x) + abs(self.st.p[w]["y"] - y) > 1e-6:
                    raise RuntimeError(f"重放对不上：t={r['t']} {w} 记录 ({x}, {y}) 重放 "
                                       f"({self.st.p[w]['x']}, {self.st.p[w]['y']})")
            self.world.describe(ev, P)
            self.log_gadgets()
            self.deaths += any(e["type"] == "death" for e in ev)
            self.rec.replay.append(r)
            if self.st.t % 25 == 0:
                self.rec.progress.append({"t": self.st.t, **{w: round(P[w].best[0], 1) for w in WHO}})
        self.retries = sum(1 for r in self.rec.replay if r.get("reset")) - self.deaths
        self.rec.beats = rows(src, "beats.jsonl")
        self.rec.macros = [dict(m, **({} if m.get("end") else {"end": "（这局在这里停过，接着跑）", "t1": self.st.t}))
                           for m in rows(src, "macros.jsonl")]
        for m in self.rec.macros:             # 旧局的动作也进“做过的事”
            if m["who"] in P and "at" in m:
                me = P[m["who"]]
                me.deeds = self.remember(me.deeds, f"在 列 {m['at'][0]} 行 {m['at'][1]} {m['name']} → {m['end']}",
                                         (1, m.get("s0", round(m["t0"] * 0.2, 1))), DEEDS_LOG)
        self.rec.thoughts, self.models.calls = rows(src, "thoughts.jsonl"), rows(src, "responses.jsonl")
        self.rec.pauses = rows(src, "pauses.jsonl")
        self.pauses = len(self.rec.pauses)
        for r in rows(src, "talk.jsonl"):
            self.rec.add_talk(r)
        if os.path.exists(os.path.join(src, "prompts.jsonl")):
            open(self.rec.path("prompts.jsonl"), "w", encoding="utf-8").write(
                open(os.path.join(src, "prompts.jsonl"), encoding="utf-8").read())
        for w in WHO:
            me = P[w]
            me.system_prompt = ""              # 接着跑时按当前地图重新生成并缓存静态系统提示词
            me.history = []                    # 对话历史从空开始，由已恢复的 board/plan/deeds/gadget_log 衔接
            self.set_board(w, read(os.path.join(src, f"board_{w}.md")))
            mine = [x for x in self.rec.thoughts if x["who"] == w]
            if mine:
                me.plan, me.plan_t = mine[-1]["plan"], mine[-1]["t1"]
                me.mood = next((x.get("mood") for x in reversed(mine) if x.get("mood")), "") or ""
                me.last_think = mine[-1]["t0"]
            me.cur = mc.idle(self.st.p[w])
            me.last_think = min(me.last_think, self.st.t - MIN_THINK_GAP)   # 接上的第一拍两人马上各想一次
            self.add_wake(me, "动作做完了")
            self.check_wait(w)                 # 站着不动会死（比如停在往下沉的吊台上）就照实说
        self.wall_seen = {t["text"] for t in self.world.wall()}
        self.emit(f"# 接着跑 {src}：重放了 {len(self.rec.beats)} 拍（t={self.st.t}），位置逐拍对上；死过 {self.deaths} 次")

    # ---------- 一局 ----------
    def cost(self):
        return self.models.cost()

    @staticmethod
    def _is_wait(name):
        """主动守候的动作名：站着等 N 秒、原地守候/等…（WaitUntil 各 kind）。"""
        name = name or ""
        return name.startswith("站着等") or "守候" in name or name.startswith("原地等")

    def play(self, max_beats, stop_row=None, max_cost=None):
        self.emit(f"# 开局 {self.level}  目录 {self.dir}")
        won = False
        P = self.people
        try:
            self.pause("刚进门，第一眼" if not self.rec.beats else "接着玩（这局停过一次）")
            if self.models.fatal:
                self.emit(f"# 模型调用出错，停：{self.models.fatal}")
                max_beats = 0
            for i in range(max_beats):
                ev, won = self.tick()
                if self.models.fatal:
                    self.emit(f"# 模型调用出错，停：{self.models.fatal}")
                    break
                b = self.rec.beats[-1]
                line = f"t={self.st.t:>4} 死{self.deaths}  " + "  ".join(
                    f"{NAME[w]}[{b[w]['move']}] {b[w]['result']}" + (f" ▶{b[w]['start']}" if b[w].get('start') else "")
                    + (f" 「{b[w]['say']}」" if b[w]['say'] else "") for w in WHO)
                if ev:
                    line += f"  事件{[e['type'] for e in ev]}"
                self.emit(line)
                if i % 10 == 0:
                    self.flush()
                if won:
                    break
                if stop_row is not None and all(self.st.p[w]["y"] <= stop_row for w in WHO):
                    self.emit(f"# 两人都到了第 {stop_row} 行以上，停")
                    break
                if max_cost is not None and self.cost() > max_cost:
                    self.emit(f"# 花费 ${self.cost():.3f} 超过上限 ${max_cost}，停")
                    break
        finally:
            self.flush()
            self.models.shutdown()
        talk, R = self.rec.talk, self.rec
        board, plan = {w: P[w].board for w in WHO}, {w: P[w].plan for w in WHO}
        summary = {"won": won, "beats": len(R.beats), "ticks": self.st.t, "deaths": self.deaths,
                   "retries": self.retries, "pauses": self.pauses, "thoughts": len(R.thoughts),
                   "bad": self.models.bad,
                   "said": {w: sum(1 for r in talk if r["who"] == w and not r.get("paused")) for w in WHO},
                   "thinks": {w: sum(1 for x in R.thoughts if x["who"] == w) for w in WHO},
                   "best_row": {w: round(P[w].best[0], 1) for w in WHO},
                   "macros": {w: sum(1 for m in R.macros if m["who"] == w) for w in WHO},
                   "idle_beats": {w: sum(1 for b in R.beats if b[w]["macro"] == "站着不动") for w in WHO},
                   "wait_beats": {w: sum(1 for b in R.beats if self._is_wait(b[w]["macro"])) for w in WHO},
                   "stopped": self.models.fatal,
                   "cost_usd": round(self.cost(), 4),
                   "list_cost_usd": round(self.models.list_cost(), 4),
                   "models": {w: self.models.label(w) for w in WHO},
                   "progress": R.progress,
                   "leaks": R.leak_check(board, plan), "board": board, "plan": plan, "dir": self.dir}
        if won:
            summary["result"] = self.st.result()
        json.dump(summary, open(R.path("summary.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        return summary


# ---------- 自测用的假大脑（在后台线程里答：不读局面，主线程同时在推时间） ----------
def mock_brain(steps=None):
    n = {w: 0 for w in WHO}

    def brain(who, run, mode, round_i):
        n[who] += 1
        # 打算里带上名字：两人念头数错开时，“第 4 个打算”会在两人之间撞车，查泄漏误报
        return {"say": f"（自测）第 {n[who]} 个念头", "plan": f"（自测）{NAME[who]} 第 {n[who]} 个打算",
                "board": f"- {NAME[who]} 的思考板（自测）", "steps": (steps or {}).get(who, [])}
    return brain


def solution_keys(level="adventure:1"):
    return json.load(open(os.path.join(HERE, "关卡", "solution_" + level.replace(":", "_") + ".json"),
                          encoding="utf-8"))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", default="adventure:1")
    ap.add_argument("--out", default=os.path.join(HERE, "实战记录"))
    ap.add_argument("--max-beats", type=int, default=300)
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--mock-death", action="store_true")
    ap.add_argument("--stop-row", type=float, default=None, help="两人都到这一行以上（行号更小）就停")
    ap.add_argument("--max-cost", type=float, default=1.0, help="API 花费（美元）超过这么多就停")
    ap.add_argument("--resume", default=None, help="停下的一局的目录：重放到停下那一刻接着跑（--max-beats 算整局的总拍数）")
    ap.add_argument("--extra", default=None, help="目录，里面的 fire.md / water.md 原样接在各自人设最后（用户要额外帮一把时用）")
    a = ap.parse_args()
    brain, auto = None, None
    if a.mock:
        brain, auto = mock_brain(), solution_keys(a.level)
    elif a.mock_death:
        brain = mock_brain({"fire": ["往右一直走"], "water": ["站着不动"]})
    if brain:
        foresee.SKILL_ALL, foresee.WHOLE_ALL = 200, 500   # 自测：身体找路只试一点点，省时间（流程照旧）
    run = Run(a.level, a.out, brain, auto)
    if a.extra:
        for w in WHO:
            f = os.path.join(a.extra, f"{w}.md")
            if os.path.exists(f):
                text = read(f).strip()
                run.people[w].persona = run.people[w].persona.rstrip() + "\n\n" + text
                open(run.rec.path(f"extra_{w}.md"), "w", encoding="utf-8").write(text + "\n")
    if a.resume:
        run.resume(a.resume)
    print(json.dumps(run.play(a.max_beats - len(run.rec.beats), a.stop_row, a.max_cost),
                     ensure_ascii=False, indent=1))
