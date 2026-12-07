"""记录：一局的全部记录都在这里（实战记录/下的各个目录）。调度器只往里加，prompts.py 只读。"""
import json
import os
import time

from common import OTHER, read


class Records:
    def __init__(self, out):
        base = os.path.join(out, time.strftime("run_%Y%m%d_%H%M%S"))
        n = 0
        while os.path.exists(base + (f"_{n}" if n else "")):
            n += 1
        self.dir = base + (f"_{n}" if n else "")
        os.makedirs(self.dir)
        self.talk = []          # 说的话（talk.jsonl）
        self.replay = []        # 每拍坐标和事件（replay.jsonl）
        self.beats = []         # 每拍按键、动作、打算、听到和接的话（beats.jsonl）
        self.macros = []        # 做完了的宏动作（macros.jsonl；还在做的在各人的 open_macro 里）
        self.pauses = []        # 死后停顿（pauses.jsonl）
        self.thoughts = []      # 每个念头（thoughts.jsonl）
        self.progress = []      # 每 25 拍两人最高到过哪一行

    def path(self, name):
        return os.path.join(self.dir, name)

    def now(self):
        """记到第几拍了（说话、听话按这个算）。"""
        return len(self.beats)

    def emit(self, text=""):
        print(text, flush=True)
        with open(self.path("live.txt"), "a", encoding="utf-8") as f:
            f.write(text + "\n")

    def add_talk(self, row):
        self.talk.append(row)
        open(self.path("talk.jsonl"), "a", encoding="utf-8").write(json.dumps(row, ensure_ascii=False) + "\n")

    def rewrite_talk(self):
        """说的话有改动（回入口时没说完的话作废）：整份重写。"""
        with open(self.path("talk.jsonl"), "w", encoding="utf-8") as f:
            for row in self.talk:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def write_board(self, who, text):
        open(self.path(f"board_{who}.md"), "w", encoding="utf-8").write(text)

    def flush(self, open_macros, calls):
        for name, rows in (("replay.jsonl", self.replay), ("beats.jsonl", self.beats),
                           ("macros.jsonl", self.macros + [m for m in open_macros if m]),
                           ("pauses.jsonl", self.pauses), ("thoughts.jsonl", self.thoughts),
                           ("responses.jsonl", calls)):
            with open(self.path(name), "w", encoding="utf-8") as f:
                for row in list(rows):
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def leak_check(self, board, plan):
        """一个人的 prompt 里不该出现对方思考板、对方打算里的句子。"""
        leaks = 0
        for ln in read(self.path("prompts.jsonl")).splitlines():
            row = json.loads(ln)
            o = OTHER[row["who"]]
            for s in (board[o] + "\n" + plan[o]).splitlines():
                s = s.strip("- ").strip()
                mine = board[row["who"]] + plan[row["who"]]
                if len(s) >= 6 and s not in mine and s in row["user"]:
                    leaks += 1
        return leaks


def rows(src, name):
    """读回停下的一局的某个记录文件（接着跑用）。"""
    f = os.path.join(src, name)
    return [json.loads(ln) for ln in open(f, encoding="utf-8") if ln.strip()] if os.path.exists(f) else []
