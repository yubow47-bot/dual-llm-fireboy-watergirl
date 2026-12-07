"""两个人是谁、时间怎么算、按键怎么写：各个模块共用的常数和小工具。"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
WHO = ("fire", "water")
NAME = {"fire": "Claude", "water": "大肥鱼"}
SEEN = {"fire": "小克", "water": "大肥鱼"}   # 对方嘴里/眼里怎么叫这个人（大肥鱼管 Claude 叫小克）
OTHER = {"fire": "water", "water": "fire"}
PERSONA = {"fire": "人设/claude_persona.md", "water": "人设/deepseek_persona.md"}

# ---- 事件驱动的脑子（不再每 2 秒硬想一次）：有事才想，想完很快生效 ----
THINK_DELAY = int(os.environ.get("THINK_DELAY", "2"))         # 念头开始到生效的反应延迟：2 拍 = 0.4 秒
BRAIN_BEATS = THINK_DELAY                                     # 旧名字，工具脚本还在用：就是念头的延迟
MAX_SILENT_BEATS = int(os.environ.get("MAX_SILENT_BEATS", "30"))   # 没有任何事时的兜底唤醒：30 拍 = 6 秒
MIN_THINK_GAP = int(os.environ.get("MIN_THINK_GAP", "5"))     # 两个念头开始之间至少隔这么多拍（防事件连发时狂调模型）
# 身体“站着不动”（排着的步子做完了、脑子又没点新的）时，隔这么多拍再想一次：10 拍 = 2 秒，和旧版“每 2 秒想一次”的节奏一样。
# 不然脑子没给步子、或动作在她想的时候刚好做完，身体空站着只能等 MAX_SILENT_BEATS（6 秒）的兜底。
IDLE_THINK_BEATS = int(os.environ.get("IDLE_THINK_BEATS", "10"))
BOARD_LINES = 12
SAY_CHARS = int(os.environ.get("SAY_CHARS", "160"))          # 一句话最多这么多字，超了在标点处截并告诉她（提高到 160，防开局和配合分工被腰斩）
HISTORY_TURNS = int(os.environ.get("HISTORY_TURNS", "8"))    # 每人滚动对话历史最多保留最近多少轮完整念头对话
SPEAK_DELAY = int(os.environ.get("SPEAK_DELAY", "2"))         # 说出口到对方听到：2 拍 = 0.4 秒（实时协作，不再按字数锁嘴）
SPEAK_CPS = 5             # 旧名字：一秒约 5 个字（现在不再按它算说话时长，只留给老记录和工具）
HEAR_BEATS = 50           # 对方说完 10 秒内的话还看得到
MAX_STEPS = 6             # 脑子一次最多点几步（含收尾的守候）
FIX_MAX = 20              # “去哪儿”走岔了，身体自己重找路的次数上限（防物理怪情况下死循环）
RETRY_BEATS = 3           # “去哪儿”暂时去不了：身体原地等，每这么多拍再试一次
GADGET_LOG = 14           # 机关见闻最多记这么多条（跨命）
DEEDS_LOG = 10            # 做过的事最多记这么多条（跨命，同样的并成一条）

REV = {"L": "←", "R": "→", "J": "↑"}


def read(p):
    return open(p, encoding="utf-8").read() if os.path.exists(p) else ""


def move_str(ks):
    return "".join(REV[k] for k in ("L", "R", "J") if k in ks) or "站着"

