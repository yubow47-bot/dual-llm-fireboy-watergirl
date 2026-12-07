"""字符图的另一种写法：每一行写成一段一段（“列 0–12 实心，列 13–37 空”），不用数第几个字符。
信息和字符图完全一样，只是列号直接写出来。"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import kernel  # noqa: E402

NAMES = {"#": "实心", ".": "空", "◣": "地面斜坡◣", "◢": "地面斜坡◢", "◤": "天花板斜坡◤", "◥": "天花板斜坡◥",
         "~": "水", "^": "岩浆", "%": "绿色毒池", "r": "红钻", "b": "蓝钻", "F": "红门", "W": "蓝门",
         "L": "拉杆", "B": "按钮", "X": "箱子", "=": "会动的平台", "f": "火男孩", "w": "冰女孩"}

LEGEND = """怎么读：每一行从左到右分成一段一段，写出每段是什么、占哪几列。
  实心：墙、地面、平台都算。能站的地方是实心正上方那一格；人在实心下面时，头顶是实心的，顶不上去。
  地面斜坡◣◢：斜面朝上，能从低处走上去、从高处走下来（◣ 左高右低，◢ 左低右高）。
  天花板斜坡◤◥：斜面朝下，在头顶上，从下面上不去也穿不过去（它的顶面是平的，可以从上面站）。
  水、岩浆、绿色毒池：都在地面那一行，人走进去就会碰到。
  行号从上往下 0–28，列号从左往右 0–38。人写在他站的那一格（脚下是下一行）。"""


def runs_map(g, names=NAMES):
    rows = [ln[4:] for ln in kernel.render(g).splitlines() if ln.startswith("行")]
    out = []
    for r, line in enumerate(rows):
        segs, a = [], 0
        for c in range(1, len(line) + 1):
            if c == len(line) or line[c] != line[a]:
                name = names.get(line[a], line[a])
                segs.append(f"列 {a} {name}" if c - 1 == a else f"列 {a}–{c - 1} {name}")
                a = c
        out.append(f"行 {r}：" + "，".join(segs))
    return LEGEND + "\n" + "\n".join(out)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    g = kernel.load("adventure:1")
    g.beat({})
    print(runs_map(g))
