"""把一局跑成一张能点的 HTML 时间线：谁说了什么、下了什么命令、实际发生了什么、人在哪。

用法：python render_view.py 实战记录\\冒险4_通关
"""
import html
import json
import os
import re
import sys

import kernel

CELL = 18
COLOR = {"fire": "#ff7a45", "water": "#4dabf7"}
NAME = {"fire": "Claude", "water": "大肥鱼"}
WHO_CN = {"fire": "火人", "water": "水人"}
POOL_COLOR = {"5": "#1c4b82", "51": "#1c4b82", "52": "#1c4b82",
              "6": "#7a1c1c", "61": "#7a1c1c", "62": "#7a1c1c",
              "7": "#3d1c5a", "71": "#3d1c5a", "72": "#3d1c5a"}
WALL = {"1", "-1", "-2", "-3", "-4"}


def parse_live(path):
    segs = []
    cur = None
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        m = re.match(r"--- 第(\d+)段\s+t=(\d+)→(\d+)\s+死(\d+)\s+钻(\{.*?\})\s+事件(\[.*\])$", line)
        if m:
            cur = {"i": int(m.group(1)), "t0": int(m.group(2)), "t1": int(m.group(3)),
                   "deaths": int(m.group(4)),
                   "events": json.loads(m.group(6).replace("'", '"')),
                   "players": {}}
            segs.append(cur)
            continue
        m = re.match(r"  (Claude|大肥鱼)：(.*?)\s+\[(.*)\]$", line)
        if m and cur is not None:
            who = "fire" if m.group(1) == "Claude" else "water"
            cur["players"][who] = {"say": m.group(2), "act": m.group(3), "result": ""}
            continue
        m = re.match(r"      → (.*)$", line)
        if m and cur is not None and cur["players"]:
            last = list(cur["players"].values())[-1]
            last["result"] = m.group(1)
    return segs


def load_beats(run_dir):
    p = os.path.join(run_dir, "replay.jsonl")
    rows = []
    for line in open(p, encoding="utf-8"):
        rows.append(json.loads(line))
    return rows


def paths_by_segment(segs, beats):
    for s in segs:
        s["paths"] = {"fire": [], "water": []}
        for r in beats:
            if "pos" not in r:
                continue
            if s["t0"] < r["t"] <= s["t1"]:
                for w in ("fire", "water"):
                    if r["pos"].get(w):
                        s["paths"][w].append(r["pos"][w])
    return segs


def base_svg(st):
    out = []
    for r, row in enumerate(st.grid):
        for c, t in enumerate(row):
            x, y = c * CELL, r * CELL
            if t == "1":
                fill = "#23262e"
            elif t in ("-1", "-2", "-3", "-4"):
                fill = "#33384a"
            elif t in POOL_COLOR:
                fill = POOL_COLOR[t]
            else:
                fill = "#101216"
            out.append(f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" fill="{fill}"/>')
    for f in st.gem_fix:
        ud = f.userData
        c, r = ud["pos"]
        col = "#ff5c5c" if ud["gem"] == "fire" else "#4dabf7"
        cx, cy = c * CELL + CELL / 2, r * CELL + CELL / 2
        out.append(f'<rect x="{cx - 4}" y="{cy - 4}" width="8" height="8" fill="{col}" '
                   f'transform="rotate(45 {cx} {cy})" opacity=".85"/>')
    for who, ch in (("fire", "F"), ("water", "W")):
        d = st.doors[who]
        c, r = d["x"], d["y"] + 0.5
        out.append(f'<rect x="{c * CELL + 2}" y="{r * CELL + 2}" width="{CELL - 4}" '
                   f'height="{CELL - 4}" fill="none" stroke="{COLOR[who]}" stroke-width="2"/>')
        out.append(f'<text x="{c * CELL + CELL / 2}" y="{r * CELL + 13}" font-size="11" '
                   f'text-anchor="middle" fill="{COLOR[who]}">{ch}</text>')
    return "".join(out)


def seg_svg(segs):
    """每段的轨迹，单独一组，方便点选高亮。"""
    groups = []
    for idx, s in enumerate(segs):
        parts = []
        for w in ("fire", "water"):
            pts = s["paths"][w]
            if len(pts) < 2:
                continue
            d = " ".join(f"{p[0] * CELL + CELL / 2:.1f},{p[1] * CELL + CELL / 2:.1f}" for p in pts)
            parts.append(f'<polyline points="{d}" fill="none" stroke="{COLOR[w]}" '
                         f'stroke-width="3" stroke-linecap="round" stroke-linejoin="round" '
                         f'stroke-dasharray="0" opacity=".9"/>')
            end = pts[-1]
            parts.append(f'<circle cx="{end[0] * CELL + CELL / 2:.1f}" '
                         f'cy="{end[1] * CELL + CELL / 2:.1f}" r="4" fill="{COLOR[w]}"/>')
        groups.append(f'<g class="seg" data-i="{idx}" opacity="0">' + "".join(parts) + "</g>")
    return "".join(groups)


def card(s):
    ev = " ".join(f'<span class="badge {e}">{e}</span>' for e in s["events"])
    rows = []
    for w in ("fire", "water"):
        p = s["players"].get(w, {"say": "", "act": "", "result": ""})
        rows.append(f"""
        <div class="p {w}">
          <div class="who">{NAME[w]}<small>{WHO_CN[w]}</small></div>
          <div class="bubble">{html.escape(p['say'])}</div>
          <div class="act">{html.escape(p['act'])}</div>
          <div class="res">{html.escape(p['result'])}</div>
        </div>""")
    return f"""
    <section class="card" data-i="{s['i'] - 1}">
      <div class="head">
        <span class="no">第 {s['i']} 段</span>
        <span class="t">t={s['t0']}→{s['t1']}</span>
        <span class="t">死 {s['deaths']}</span>
        {ev}
      </div>
      <div class="grid">{''.join(rows)}</div>
    </section>"""


def build(run_dir):
    segs = paths_by_segment(parse_live(os.path.join(run_dir, "live.txt")), load_beats(run_dir))
    summ = {}
    sp = os.path.join(run_dir, "summary.json")
    if os.path.exists(sp):
        summ = json.load(open(sp, encoding="utf-8"))
    level = "adventure:1"
    st = kernel.load(level)
    w, h = st.w * CELL, st.h * CELL
    data = json.dumps([{"i": s["i"], "t0": s["t0"], "t1": s["t1"]} for s in segs], ensure_ascii=False)
    return f"""<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<title>冰火人 · 一局回放</title>
<style>
  :root {{ --bg:#0b0d10; --fg:#e6e9ef; --dim:#8b93a1; --line:#1e2229; --card:#13161b; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--fg);
         font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif; }}
  header {{ padding:18px 24px 10px; border-bottom:1px solid var(--line); position:sticky; top:0;
           background:rgba(11,13,16,.94); backdrop-filter:blur(8px); z-index:5; }}
  h1 {{ font-size:16px; margin:0 0 6px; letter-spacing:.5px; }}
  .meta {{ color:var(--dim); font-size:12px; }}
  .stage {{ display:flex; gap:20px; padding:16px 24px; align-items:flex-start; }}
  .mapwrap {{ position:sticky; top:92px; }}
  svg {{ display:block; border:1px solid var(--line); border-radius:6px; background:#0e1014; }}
  .legend {{ color:var(--dim); font-size:12px; margin-top:8px; }}
  .legend b {{ font-weight:600; }}
  .dot {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:5px; }}
  .controls {{ margin-top:10px; display:flex; gap:8px; }}
  button {{ background:#1b2027; color:var(--fg); border:1px solid #2a313c; border-radius:6px;
           padding:6px 12px; cursor:pointer; font-size:13px; }}
  button:hover {{ background:#222934; }}
  #timeline {{ flex:1; min-width:340px; max-height:calc(100vh - 130px); overflow:auto;
              padding-right:6px; }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:10px;
          margin-bottom:12px; padding:12px 14px; opacity:.55; transition:opacity .2s, border-color .2s; }}
  .card.on {{ opacity:1; border-color:#39414f; box-shadow:0 0 0 1px #39414f inset; }}
  .head {{ display:flex; gap:12px; align-items:center; font-size:12px; color:var(--dim);
          margin-bottom:10px; }}
  .no {{ color:var(--fg); font-weight:600; }}
  .badge {{ padding:1px 7px; border-radius:99px; font-size:11px; background:#222832; }}
  .badge.death {{ background:#43171b; color:#ff8a8a; }}
  .badge.gem {{ background:#1d3a2a; color:#7ddfa8; }}
  .grid {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
  .p {{ border-top:2px solid transparent; padding-top:6px; }}
  .p.fire {{ border-color:{COLOR['fire']}; }}
  .p.water {{ border-color:{COLOR['water']}; }}
  .who {{ font-size:12px; color:var(--dim); }}
  .who small {{ margin-left:6px; opacity:.6; }}
  .bubble {{ margin:6px 0 8px; font-size:14px; }}
  .act {{ font-family:ui-monospace,Consolas,monospace; font-size:12px; color:#c9d1d9;
         background:#0e1116; border:1px solid #222833; border-radius:5px; padding:4px 8px;
         display:inline-block; }}
  .res {{ margin-top:7px; font-size:12px; color:var(--dim); }}
  footer {{ color:var(--dim); font-size:12px; padding:8px 24px 24px; }}
</style></head>
<body>
<header>
  <h1>森林冰火人 · 一局回放</h1>
  <div class="meta">{level} · {len(segs)} 段 · {summ.get('ticks', 0)} 拍 · 死 {summ.get('deaths', 0)}
    · 火人进门前都在列 20 附近打转</div>
</header>
<div class="stage">
  <div class="mapwrap">
    <svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">
      {base_svg(st)}
      <g id="paths">{seg_svg(segs)}</g>
    </svg>
    <div class="legend">
      <span class="dot" style="background:{COLOR['fire']}"></span>Claude / 火人&nbsp;&nbsp;
      <span class="dot" style="background:{COLOR['water']}"></span>大肥鱼 / 水人
      <br>点右边的段，地图上会只亮出那一段的走位。
    </div>
    <div class="controls">
      <button id="play">▶ 从头放</button>
      <button id="prev">上一段</button>
      <button id="next">下一段</button>
    </div>
  </div>
  <div id="timeline">
    {''.join(card(s) for s in segs)}
  </div>
</div>
<footer>每段的“命令”是模型当时交的那一句；“结果”是代码执行完如实报回去的话。</footer>
<script>
const SEGS = {data};
let cur = -1, timer = null;
function show(i) {{
  if (i < 0 || i >= SEGS.length) return;
  cur = i;
  document.querySelectorAll('.card').forEach((c, j) => c.classList.toggle('on', j === i));
  document.querySelectorAll('#paths .seg').forEach((g, j) => g.setAttribute('opacity', j === i ? 1 : 0.10));
  document.querySelectorAll('.card')[i].scrollIntoView({{behavior:'smooth', block:'center'}});
}}
function play() {{
  clearInterval(timer);
  show(0);
  timer = setInterval(() => {{ if (cur + 1 >= SEGS.length) clearInterval(timer); else show(cur + 1); }}, 1800);
}}
document.querySelectorAll('.card').forEach((c, i) => c.addEventListener('click', () => show(i)));
document.getElementById('play').onclick = play;
document.getElementById('next').onclick = () => show(Math.min(cur + 1, SEGS.length - 1));
document.getElementById('prev').onclick = () => show(Math.max(cur - 1, 0));
show(0);
</script>
</body></html>"""


if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else "."
    out = os.path.join(d, "view.html")
    open(out, "w", encoding="utf-8").write(build(d))
    print(out)
