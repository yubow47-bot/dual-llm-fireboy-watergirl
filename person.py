"""一个人：脑子、身体、嘴、记忆，都在她自己身上。

调度器（play.py）每拍推她；给模型看的文字（prompts.py）只读她。
回到入口（死了、重来）时哪些清掉、哪些记着，由她自己的 new_life() 定：
  清掉的是这条命里手上、眼前的事（正在做的动作、排着的步子、手指按着的键）；
  记着的是人本来就记得的（打算、思考板、心情、机关见闻、做过的事、踩过哪里、最高到过哪、说过和听过的话）。
"""
import macro as mc
from common import HISTORY_TURNS, OTHER


class Person:
    def __init__(self, who, persona, p):
        self.who, self.other = who, OTHER[who]
        self.persona = persona
        self.system_prompt = ""    # 本局缓存的静态系统提示词（含人设、静态地图与规则；跨命保留）
        self.history = []          # 滚动对话历史：[{"role": "user"|"assistant", "content": str}]（纯文本不含图片；跨命保留）
        # ---- 脑子（一直在想：一个念头想完马上接着想下一个） ----
        self.plan = ""             # 当前打算
        self.plan_t = 0            # 打算是哪一拍想好的
        self.board = ""            # 思考板
        self.mood = ""             # 她自己写的此刻心情
        self.thinking = None       # 正在想的念头：(future, 开始拍, 生效拍, 开始时的位置, 开始时的拉杆, 本轮摘要)
        self.last_think = 0        # 上一个念头开始的拍
        self.wake_reasons = []     # 触发下一次思考的原因（动作做完了、收到了对方的话、机关状态变了、守候结束…）
        self.last_heard_id = -1    # 已经处理过的对方最新一句在 rec.talk 里的下标
        self.say_cut_note = ""     # 上一句太长被截了：下个念头告诉她
        self.last_lever_snap = None   # 上个念头开始时各拉杆倒向哪边（想的时候拉杆变过没有）
        self.stale_streak = 0      # 连着几个念头因为“想的时候局面变了”被丢掉盲走的步子（防来回丢）
        self.why = ""              # 停下来想的原因（进门、死了、重来）；平时一直在想，没有原因
        self.menu_seen = {}        # 这个念头开始时看到的菜单：编号 -> (key, 名字, 手感)
        self.want_again = False    # 想好了要按重来
        self.seen = []             # 上个念头以来发生的事（世界的事 + 身体报的事）
        self.imagined = []         # 上个念头里“想一想”的答案（imagine.py），下个念头看一次
        # ---- 身体（不想，只照步子做） ----
        self.steps = []            # 排着的步子：[(key, 名字, 点的时候的手感)]
        self.switch = False        # 脑子刚点了新的步子：手上没做完的也换（落了地再换）
        self.cur = mc.idle(p)      # 正在做的动作
        self.react = 0             # 出了意外：手指照原样再按几拍才换（0.2 秒反应）
        self.hold = set()          # 上一拍实际按着的键
        self.open_macro = None     # 正在做的动作的记录（做完了进 macros.jsonl）
        # ---- 嘴 ----
        self.mouth_until = 0       # 嘴说到哪一拍才说完
        self.to_say = ""           # 想说、嘴还占着的话（只留最新一句）
        # ---- 记忆（跨命记着，人也记得） ----
        self.hist = []             # 较长的动作记录：(拍, 列, 行, 着地, 按了跳)
        self.walked = {}           # 行 -> 踩过的列
        self.last_ground = (None, None)
        self.best = (p["y"], 0)    # (最高到过的行, 哪一拍)
        self.gadget_log = []       # 机关见闻：[{看到的事, 哪几次(第几条命, 秒)}]，同样的事并成一条
        self.deeds = []            # 做过的事：[{在哪儿做了什么 → 怎么结束的, 哪几次}]，同样的并成一条

    def new_life(self, p):
        """回到入口：手上、眼前的事清掉，记得的留着（含对话历史 self.history 与静态系统提示词 self.system_prompt）。"""
        self.cur = mc.idle(p)
        self.steps, self.switch = [], False
        self.react = 0
        self.hold = set()
        self.last_ground = (None, None)
        self.mouth_until = 0       # 嘴里没说完的话随命作废（旧命的话不跨命说完、也不占嘴）
        self.to_say = ""
        self.wake_reasons = []     # 旧命的唤醒原因作废
        self.say_cut_note = ""
        self.last_lever_snap = None
        self.stale_streak = 0

    def remember_turn(self, user_digest, assistant_reply, max_turns=HISTORY_TURNS):
        """把本轮纯文本摘要与模型简洁决策记进滚动对话历史，最多保留最近 max_turns 轮（max_turns * 2 条）。"""
        if max_turns <= 0:
            self.history = []
            return
        self.history.append({"role": "user", "content": str(user_digest)})
        self.history.append({"role": "assistant", "content": str(assistant_reply)})
        limit = max_turns * 2
        if len(self.history) > limit:
            self.history = self.history[-limit:]

    def drop_thought(self):
        """出大事（死了、重来）：正在想的作废（调用还在后台跑，结果不要了）。"""
        self.thinking = None

    def set_plan(self, text, t):
        if text and str(text).strip():
            self.plan = str(text).strip()[:300]
            self.plan_t = t

    def track(self, p, keys, t):
        """这一拍之后记下她的身体感：踩过哪里、最高到过哪、较长的动作记录。"""
        if p["ground"]:
            r, c = round(p["y"]), round(p["x"])
            row = self.walked.setdefault(r, set())
            lr, lc = self.last_ground
            if lr == r and abs(c - lc) <= 3:           # 跑得快一拍跨一格多，中间也算踩过
                row.update(range(min(c, lc), max(c, lc) + 1))
            row.add(c)
            self.last_ground = (r, c)
            if p["y"] < self.best[0] - 0.5:            # 最高到过：只算站稳的地方
                self.best = (p["y"], t)
        else:
            self.last_ground = (None, None)
        self.hist = (self.hist + [(t, p["x"], p["y"], p["ground"], "J" in keys)])[-150:]

    def lingering(self):
        """在这一带（左右 3 格、上下 2 格）连着待了多久、起跳了几次。"""
        h = self.hist
        if not h:
            return 0, 0
        x, y = h[-1][1], h[-1][2]
        n = jumps = 0
        for r in reversed(h):
            if abs(r[1] - x) > 3 or abs(r[2] - y) > 2:
                break
            n += 1
            jumps += r[4]
        return n * 0.2, jumps
