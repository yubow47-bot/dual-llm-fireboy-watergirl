"""把 play.py 的一局做成回放网页：地图上两个人在跑，头顶冒出说的话（从开口到说完，对方说完才听到），
下面是两人手上按着的键、手正在做的动作、脑子里的打算，死亡标红，死了时弹出两人停下来说的话。

用法：python render_replay.py 实战记录\\冒险4_通关    → 生成 replay.html
"""
import json
import os
import re
import sys

import kernel
import render_view

CELL = 20
render_view.CELL = CELL


def load(path):
    p = os.path.join(path)
    if not os.path.exists(p):
        return []
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def build(run_dir, level="adventure:1"):
    replay = load(os.path.join(run_dir, "replay.jsonl"))
    beats = load(os.path.join(run_dir, "beats.jsonl"))
    pauses = load(os.path.join(run_dir, "pauses.jsonl"))
    pause_at = {p["t"]: p for p in pauses}
    talk = load(os.path.join(run_dir, "talk.jsonl"))
    timed = any("end" in r for r in talk)           # 说话要花时间以后的局：按 talk.jsonl 的开口/说完放气泡
    said_at = {}
    for r in talk:
        if timed and not r.get("paused") and r["say"]:
            said_at.setdefault(r["beat"], []).append(r)

    # 一拍一条：位置帧、按键、说话、事件、暂停
    out, bi = [], 0
    for row in replay:
        if row.get("reset"):
            continue
        b = beats[bi] if bi < len(beats) else None
        bi += 1
        if b is None:
            break
        frames = [[round(f["fire"][0], 2), round(f["fire"][1], 2),
                   round(f["water"][0], 2), round(f["water"][1], 2),
                   [[round(a, 2) for a in q[:2]] for q in f.get("plat", []) + f.get("pulley", [])],
                   [[round(a, 2) for a in q[:2]] for q in f.get("box", [])]] for f in row.get("frames", [])]
        if not frames:
            frames = [[*row["pos"]["fire"], *row["pos"]["water"]]]
        ev = []
        for e in row.get("ev", []):
            if e["type"] == "death":
                ev.append({"type": "death", "who": e.get("who"), "by": e.get("by", "")})
            elif e["type"] in ("gem", "win"):
                ev.append({"type": e["type"], "who": e.get("who")})
        i = len(out)
        if timed:      # [话, 顺嘴接的?, 说完那一拍]
            s = [[[r["say"], r.get("by") == "ear", r.get("end", i)] for r in said_at.get(i, []) if r["who"] == w]
                 for w in ("fire", "water")]
        else:
            s = [[[x, False, i + max(2, len(x) // 5)]] if x else []
                 for x in (" ".join(y for y in (b[w]["say"], b[w].get("reply", "")) if y) for w in ("fire", "water"))]
        item = {"t": row["t"], "k": [row["fire"], row["water"]], "f": frames, "s": s, "e": ev,
                "m": [b["fire"].get("macro", ""), b["water"].get("macro", "")],
                "pl": [b["fire"].get("plan", ""), b["water"].get("plan", "")]}
        if row["t"] in pause_at:
            p = pause_at[row["t"]]
            item["p"] = {"by": p.get("by", []), "death": p.get("death", False), "rounds": [
                {w: {k: r[w].get(k) for k in ("say", "think", "notes", "plan", "board")} for w in ("fire", "water")}
                for r in p["rounds"]]}
        out.append(item)

    st = kernel.load(level)
    w, h = st.w * CELL, st.h * CELL
    # 机关：拉杆、按钮画死；平台、箱子每帧跟着动
    mech = []
    for lv in st.levers:
        x, y = (lv["x"] + 0.5) * CELL, (lv["y"] + 0.5) * CELL
        mech.append(f'<rect x="{x - 7}" y="{y + 2}" width="14" height="5" fill="#c9a227"/>'
                    f'<line x1="{x}" y1="{y + 3}" x2="{x + 7 * lv["lean"]}" y2="{y - 9}" stroke="#ffd447" stroke-width="3"/>'
                    f'<text x="{x}" y="{y - 11}" font-size="10" fill="#ffd447" text-anchor="middle">拉杆</text>')
    for bt in st.buttons:
        x, y = (bt["x"] + 0.5) * CELL, (bt["y"] + 0.5) * CELL
        mech.append(f'<rect x="{x - 9}" y="{y + 4}" width="18" height="5" rx="2" fill="#b36bff"/>'
                    f'<text x="{x}" y="{y - 2}" font-size="10" fill="#c99bff" text-anchor="middle">按钮</text>')
    plats = [[p["hw"], p["hh"]] for p in st.platforms] + [[s["hw"], s["hh"]] for pl in st.pulleys for s in pl["sides"]]
    boxes = [b["half"] for b in st.boxes]
    data = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    deaths = sum(1 for b in out for e in b["e"] if e["type"] == "death")
    return TEMPLATE.replace("__W__", str(w)).replace("__H__", str(h)).replace("__CELL__", str(CELL)) \
        .replace("__MAP__", render_view.base_svg(st) + "".join(mech))         .replace("__PLATS__", json.dumps(plats)).replace("__BOXES__", json.dumps(boxes)).replace("__DATA__", data) \
        .replace("__META__", f"{level} · {len(out)} 拍（{len(out) * 0.2:.0f} 秒游戏时间）· 死 {deaths} 次 · "
                             f"暂停 {len(pauses)} 次 · {os.path.basename(os.path.normpath(run_dir))}")


TEMPLATE = r"""<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>冰火人回放</title>
<style>
:root { --bg:#0b0d10; --fg:#e6e9ef; --dim:#8b93a1; --line:#1e2229; --panel:#12151a;
        --fire:#ff7a45; --water:#4dabf7; --dead:#ff5c5c; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--fg);
       font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif; }
header { padding:12px 16px; border-bottom:1px solid var(--line); }
h1 { font-size:16px; margin:0 0 2px; }
.meta { color:var(--dim); font-size:12px; }
.wrap { display:flex; gap:16px; padding:14px 16px; flex-wrap:wrap; align-items:flex-start; }
.left { flex:0 1 __W__px; max-width:100%; }
.mapbox { position:relative; width:100%; }
svg { display:block; width:100%; height:auto; border:1px solid var(--line); border-radius:8px; background:#0e1014; }
.hud { display:flex; justify-content:space-between; font-size:13px; margin:8px 0; color:var(--dim); }
.hud b { color:var(--fg); font-weight:600; }
#deaths b { color:var(--dead); }
.pads { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
.pad { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:8px 10px; }
.pad h4 { margin:0 0 6px; font-size:12px; font-weight:600; }
.pad.fire h4 { color:var(--fire); } .pad.water h4 { color:var(--water); }
.keys { display:flex; gap:6px; }
.key { width:36px; height:32px; border:1px solid #2a313c; border-radius:6px; display:grid; place-items:center;
       font-size:16px; color:#59606c; background:#161a20; transition:background .05s; }
.pad.fire .key.on { background:var(--fire); color:#1a0d06; border-color:var(--fire); }
.pad.water .key.on { background:var(--water); color:#06121d; border-color:var(--water); }
.pos { font-size:11px; color:var(--dim); margin-top:6px; font-family:ui-monospace,Consolas,monospace; }
.ctrl { display:flex; gap:6px; align-items:center; margin-top:10px; flex-wrap:wrap; }
button { background:#1b2027; color:var(--fg); border:1px solid #2a313c; border-radius:6px; padding:5px 10px;
         cursor:pointer; font-size:13px; }
button:hover { background:#222934; } button.on { background:#2b3648; border-color:#3d4a63; }
input[type=range] { flex:1; min-width:140px; }
.right { flex:1 1 320px; min-width:280px; max-width:100%; display:flex; flex-direction:column; gap:10px; }
.panel { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:10px 12px; }
.panel h3 { margin:0 0 6px; font-size:13px; color:var(--dim); font-weight:600; }
#log { height:520px; overflow:auto; font-size:13px; }
.ln { display:flex; gap:8px; padding:2px 0; }
.ln .t { flex:0 0 46px; color:#5b6370; font-size:11px; font-family:ui-monospace,Consolas,monospace; padding-top:2px; }
.ln .n { flex:0 0 46px; font-size:12px; }
.ln.fire .n { color:var(--fire); } .ln.water .n { color:var(--water); }
.ln .x { flex:1; }
.ln.act .x { color:#8b93a1; font-size:12px; }
.ln.ev .x { color:var(--dead); font-weight:600; }
.ln.ps .x { color:#ffd47a; }
.ln.cur { background:#1a2029; border-radius:4px; }
.bubble { position:absolute; max-width:44%; font-size:12px; line-height:1.4; padding:5px 8px; border-radius:8px;
          pointer-events:none; transform:translate(-50%,-100%); white-space:normal; opacity:.95; }
.bubble.fire { background:#3a1d10; border:1px solid var(--fire); color:#ffd9c7; }
.bubble.water { background:#0f2537; border:1px solid var(--water); color:#d3ebff; }
.flash { position:absolute; inset:0; display:none; place-items:center; background:rgba(120,0,0,.35);
         color:#fff; font-size:22px; font-weight:700; border-radius:8px; text-shadow:0 2px 6px #000; }
.overlay { position:absolute; inset:0; display:none; background:rgba(5,7,10,.92); border-radius:8px;
           padding:14px; overflow:auto; }
.overlay h2 { margin:0 0 8px; font-size:15px; color:#ffd47a; }
.round { margin-bottom:10px; }
.round .rh { font-size:11px; color:var(--dim); margin-bottom:2px; }
.pz { margin:4px 0; font-size:13px; }
.pz .who { font-weight:600; margin-right:6px; }
.pz.fire .who { color:var(--fire); } .pz.water .who { color:var(--water); }
.pz .th { display:block; color:var(--dim); font-size:12px; margin-top:2px; }
.pz .nt { display:block; color:#9aa3b1; font-size:11px; margin-top:2px; white-space:pre-wrap;
          border-left:2px solid #2a313c; padding-left:6px; }
body.rec .ctrl, body.rec .legend, body.rec .right, body.rec header { display:none; }
body.rec .wrap { padding:8px; }
.plan { font-size:12px; color:#8b93a1; margin-top:4px; min-height:36px; line-height:1.45; }
.doing { font-size:13px; color:var(--fg); margin-top:4px; font-weight:600; }
.ln .tag { color:#5b6370; font-size:11px; margin-left:4px; }
.legend { font-size:11px; color:var(--dim); margin-top:6px; }
</style></head>
<body>
<header><h1>森林神殿 · Claude & 大肥鱼 · 实跑回放</h1><div class="meta">__META__</div></header>
<div class="wrap">
  <div class="left">
    <div class="mapbox" id="mapbox">
      <svg viewBox="0 0 __W__ __H__" id="svg">
        __MAP__
        <g id="movers"></g>
        <g id="deathmarks"></g>
        <polyline id="trF" fill="none" stroke="#ff7a45" stroke-width="2" opacity=".35"/>
        <polyline id="trW" fill="none" stroke="#4dabf7" stroke-width="2" opacity=".35"/>
        <circle id="cF" r="8" fill="#ff7a45" stroke="#0b0d10" stroke-width="2"/>
        <circle id="cW" r="8" fill="#4dabf7" stroke="#0b0d10" stroke-width="2"/>
      </svg>
      <div class="bubble fire" id="bF" style="display:none"></div>
      <div class="bubble water" id="bW" style="display:none"></div>
      <div class="flash" id="flash"></div>
      <div class="overlay" id="ov"></div>
    </div>
    <div class="hud"><span>第 <b id="tno">0</b> 拍 · <b id="sec">0.0</b> 秒</span>
      <span id="deaths">死亡 <b id="dn">0</b> 次</span></div>
    <div class="pads">
      <div class="pad fire"><h4>Claude · 火人 手上按着</h4>
        <div class="keys"><div class="key" id="kF0">←</div><div class="key" id="kF1">↑</div><div class="key" id="kF2">→</div></div>
        <div class="pos" id="pF"></div><div class="doing" id="mF"></div><div class="plan" id="plF"></div></div>
      <div class="pad water"><h4>大肥鱼 · 水人 手上按着</h4>
        <div class="keys"><div class="key" id="kW0">←</div><div class="key" id="kW1">↑</div><div class="key" id="kW2">→</div></div>
        <div class="pos" id="pW"></div><div class="doing" id="mW"></div><div class="plan" id="plW"></div></div>
    </div>
    <div class="ctrl">
      <button id="play">⏸</button>
      <button class="sp" data-sp="0.25">¼×</button><button class="sp on" data-sp="0.5">½×</button>
      <button class="sp" data-sp="1">1×</button><button class="sp" data-sp="3">3×</button>
      <input type="range" id="seek" min="0" value="0">
    </div>
    <div class="legend">气泡＝正在说（从开口到说完；说完对方才听到）。“▶”是手正在做的动作，💭 是脑子里的打算。红叉＝死在这里；死了弹窗点“继续”或等 8 秒。</div>
  </div>
  <div class="right">
    <div class="panel"><h3>说的话和手换的动作（点一行跳过去）</h3><div id="log"></div></div>
  </div>
</div>
<script>
const D = __DATA__, CELL = __CELL__, W = __W__, H = __H__, PL = __PLATS__, BX = __BOXES__;
const mv = document.getElementById('movers');
PL.forEach((p, i) => mv.insertAdjacentHTML('beforeend', `<rect id="pl${i}" width="${2*p[0]*CELL}" height="${Math.max(2*p[1]*CELL,5)}" fill="#8a7a55" stroke="#c9b27a"/>`));
BX.forEach((h, i) => mv.insertAdjacentHTML('beforeend', `<rect id="bx${i}" width="${2*h*CELL}" height="${2*h*CELL}" fill="#7a5a3a" stroke="#b08a5a"/>`));
const NAME = ['Claude', '大肥鱼'], CLS = ['fire', 'water'];
const FPS = 25;               // 1 拍 = 5 帧 = 0.2 秒
const el = id => document.getElementById(id);
// 展开成帧序列
const FR = [];                // [beatIndex, frameInBeat]
D.forEach((b, i) => b.f.forEach((_, j) => FR.push([i, j])));
const beatStart = []; { let n = 0; D.forEach((b, i) => { beatStart[i] = n; n += b.f.length; }); }
el('seek').max = FR.length - 1;
const px = v => v * CELL + CELL / 2;

// 日志
const log = el('log'), logRow = [];
D.forEach((b, i) => {
  const rows = [];
  b.s.forEach((ss, w) => ss.forEach(x => rows.push(['ln ' + CLS[w], NAME[w], x[0], x[1] ? '顺嘴' : ''])));
  b.m.forEach((m, w) => { if (m && (i === 0 || D[i - 1].m[w] !== m)) rows.push(['ln act ' + CLS[w], NAME[w], '▶ ' + m, '']); });
  b.e.forEach(e => { if (e.type === 'death') rows.push(['ln ev', '☠', (e.who === 'fire' ? 'Claude' : '大肥鱼') + ' 碰到' + e.by + '死了，两人回起点']);
                     if (e.type === 'win') rows.push(['ln ev', '🏁', '过关']); });
  if (b.p) { if (b.p.death) b.p.rounds.forEach(r => ['fire','water'].forEach((w, n) => { if (r[w] && r[w].say) rows.push(['ln ' + w, NAME[n], '☠ ' + r[w].say]); }));
             else rows.push(['ln ps', '⏸', b.p.by.map(w => w === 'fire' ? 'Claude' : '大肥鱼').join('、') + ' 喊停（' + b.p.rounds.length + ' 轮）']); }
  rows.forEach((r, k) => {
    const d = document.createElement('div'); d.className = r[0];
    d.innerHTML = '<span class="t">' + (k ? '' : '#' + b.t) + '</span><span class="n"></span><span class="x"></span>';
    d.querySelector('.n').textContent = r[1]; d.querySelector('.x').textContent = r[2];
    if (r[3]) d.querySelector('.x').insertAdjacentHTML('beforeend', '<span class="tag">' + r[3] + '</span>');
    d.onclick = () => jump(beatStart[i]);
    log.appendChild(d);
    if (!k) logRow[i] = d;
  });
});

// 死亡点
let deathsBefore = [], dc = 0;
D.forEach((b, i) => { deathsBefore[i] = dc; b.e.forEach(e => { if (e.type === 'death') dc++; }); });
function drawDeaths(upto) {
  const g = el('deathmarks'); g.innerHTML = '';
  for (let i = 0; i <= upto; i++) D[i].e.forEach(e => {
    if (e.type !== 'death') return;
    const f = D[i].f[D[i].f.length - 1], x = px(e.who === 'fire' ? f[0] : f[2]), y = px(e.who === 'fire' ? f[1] : f[3]);
    const c = e.who === 'fire' ? '#ff7a45' : '#4dabf7';
    g.insertAdjacentHTML('beforeend', `<path d="M${x-6},${y-6}L${x+6},${y+6}M${x+6},${y-6}L${x-6},${y+6}" stroke="${c}" stroke-width="3"/>`);
  });
}

let fi = 0, playing = true, speed = 0.5, acc = 0, prev = 0, hold = 0, lastBeat = -1, curRow = null;
const say = [{text:'', until:-1}, {text:'', until:-1}];

function placeBubble(w, x, y) {
  const b = el(w ? 'bW' : 'bF');
  if (!say[w].text || fi > say[w].until) { b.style.display = 'none'; return; }
  const box = el('svg').getBoundingClientRect(), s = box.width / W;
  b.style.display = 'block'; b.textContent = say[w].text;
  b.style.left = Math.min(Math.max(x * s, 80), box.width - 80) + 'px';
  b.style.top = (y * s - 12) + 'px';
}

function show(f) {
  const [i, j] = FR[f], b = D[i], p = b.f[j];
  (p[4] || []).forEach((q, k) => { const r = el('pl' + k); if (r) { r.setAttribute('x', (q[0] - PL[k][0]) * CELL + CELL/2); r.setAttribute('y', (q[1] - PL[k][1]) * CELL + CELL/2); } });
  (p[5] || []).forEach((q, k) => { const r = el('bx' + k); if (r) { r.setAttribute('x', (q[0] - BX[k]) * CELL + CELL/2); r.setAttribute('y', (q[1] - BX[k]) * CELL + CELL/2); } });
  el('cF').setAttribute('cx', px(p[0])); el('cF').setAttribute('cy', px(p[1]));
  el('cW').setAttribute('cx', px(p[2])); el('cW').setAttribute('cy', px(p[3]));
  const a = [], c = [];
  for (let g = Math.max(beatStart[i] - 40, 0); g <= f; g++) {
    const [ii, jj] = FR[g]; if (deathsBefore[ii] !== deathsBefore[i] && ii !== i) continue;
    const q = D[ii].f[jj]; a.push(px(q[0]) + ',' + px(q[1])); c.push(px(q[2]) + ',' + px(q[3]));
  }
  el('trF').setAttribute('points', a.join(' ')); el('trW').setAttribute('points', c.join(' '));
  ['F', 'W'].forEach((s, w) => { const ks = b.k[w];
    ['L', 'J', 'R'].forEach((k, n) => el('k' + s + n).classList.toggle('on', ks.includes(k)));
    el('p' + s).textContent = '列 ' + (w ? p[2] : p[0]).toFixed(1) + '　行 ' + (w ? p[3] : p[1]).toFixed(1);
    el('m' + s).textContent = b.m && b.m[w] ? '▶ ' + b.m[w] : '';
    el('pl' + s).textContent = b.pl && b.pl[w] ? '💭 ' + b.pl[w] : ''; });
  el('tno').textContent = b.t; el('sec').textContent = (b.t * 0.2).toFixed(1);
  el('dn').textContent = deathsBefore[i] + (j === b.f.length - 1 ? b.e.filter(e => e.type === 'death').length : 0);
  if (i !== lastBeat) {
    if (j === 0) b.s.forEach((ss, w) => ss.forEach(x => {
      const endF = x[2] < D.length ? beatStart[x[2]] : FR.length - 1;
      say[w] = {text: x[0], until: Math.max(endF + 10, f + 12)}; }));
    if (curRow) curRow.classList.remove('cur');
    let k = i; while (k > 0 && !logRow[k]) k--;
    curRow = logRow[k]; if (curRow) { curRow.classList.add('cur'); }
    drawDeaths(i - 1); lastBeat = i;
  }
  placeBubble(0, px(p[0]), px(p[1])); placeBubble(1, px(p[2]), px(p[3]));
  el('seek').value = f;
  // 一拍的最后一帧：死亡闪屏 / 暂停弹窗
  if (j === b.f.length - 1) {
    const d = b.e.find(e => e.type === 'death');
    if (d) { drawDeaths(i); if (!b.p) flash((d.who === 'fire' ? 'Claude' : '大肥鱼') + ' 碰到' + d.by + ' ☠'); hold = 1.6; }
    if (b.p && (playing || REC)) openPause(b.p);
  }
}
function flash(t) { const f = el('flash'); f.textContent = t; f.style.display = 'grid'; setTimeout(() => f.style.display = 'none', 1400); }
let pauseTimer = null;
function openPause(p) {
  const o = el('ov');
  let h = p.death ? '<h2>☠ 死了，停下来说两句</h2>' : '<h2>⏸ ' + p.by.map(w => w === 'fire' ? 'Claude' : '大肥鱼').join('、') + ' 喊停</h2>';
  p.rounds.forEach((r, k) => {
    h += '<div class="round"><div class="rh">第 ' + (k + 1) + ' 轮</div>';
    ['fire', 'water'].forEach((w, n) => { const x = r[w] || {};
      h += '<div class="pz ' + w + '"><span class="who">' + NAME[n] + '</span>' + esc(x.say || '（没说）') +
           (x.think ? '<span class="th">心里：' + esc(x.think) + '</span>' : '') +
           (x.plan ? '<span class="th">打算：' + esc(x.plan) + '</span>' : '') +
           (x.board ? '<span class="nt">思考板改成：<br>' + esc(x.board) + '</span>' : '') +
           (x.notes ? '<span class="nt">笔记改成：\n' + esc(x.notes) + '</span>' : '') + '</div>'; });
    h += '</div>';
  });
  h += '<button id="ovgo">继续 ▶</button>';
  o.innerHTML = h; o.style.display = 'block'; playing = false; el('play').textContent = '▶';
  el('ovgo').onclick = closePause;
  pauseTimer = setTimeout(closePause, 8000);
}
function closePause() { clearTimeout(pauseTimer); el('ov').style.display = 'none'; playing = true; el('play').textContent = '⏸';
  if (fi < FR.length - 1) fi++; prev = 0; }
function esc(s) { return String(s).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])); }
function jump(f) { el('ov').style.display = 'none'; clearTimeout(pauseTimer); fi = f; lastBeat = -1;
  say.forEach(s => s.until = -1); hold = 0; show(fi); }

function tick(ts) {
  const dt = prev ? (ts - prev) / 1000 : 0; prev = ts;
  if (playing) {
    if (hold > 0) hold -= dt;
    else { acc += dt * speed * FPS;
      while (acc >= 1 && playing && hold <= 0) { acc -= 1;
        if (fi >= FR.length - 1) { playing = false; el('play').textContent = '▶'; break; }
        fi++; show(fi); } }
  }
  requestAnimationFrame(tick);
}
el('play').onclick = () => { if (el('ov').style.display === 'block') return closePause();
  playing = !playing; el('play').textContent = playing ? '⏸' : '▶'; prev = 0; };
el('seek').oninput = e => jump(+e.target.value);
document.querySelectorAll('.sp').forEach(b => b.onclick = () => {
  document.querySelectorAll('.sp').forEach(x => x.classList.remove('on')); b.classList.add('on'); speed = +b.dataset.sp; });
window.addEventListener('resize', () => show(fi));
// 录屏模式（?rec）：不自动播，由外部一帧一帧调用
const REC = location.search.includes('rec');
if (REC) { playing = false; document.body.classList.add('rec'); }
window.recN = FR.length;
window.recStep = f => { show(f); return {ov: el('ov').style.display === 'block', fl: el('flash').style.display === 'grid'}; };
window.recClear = () => { clearTimeout(pauseTimer); el('ov').style.display = 'none'; el('flash').style.display = 'none'; playing = false; };
show(0); if (!REC) requestAnimationFrame(tick);
</script>
</body></html>"""


def level_of(run_dir):
    """这一局玩的是哪一关：live.txt 第一行写着“# 开局 adventure:4 ……”；读不到就当第 1 关。"""
    try:
        with open(os.path.join(run_dir, "live.txt"), encoding="utf-8") as f:
            m = re.search(r"开局\s+(\S+)", f.readline())
        return m.group(1) if m else "adventure:1"
    except OSError:
        return "adventure:1"


if __name__ == "__main__":
    # 用法：python render_replay.py <run 目录> [关卡，例 adventure:4；不写就从 live.txt 读]
    d = sys.argv[1] if len(sys.argv) > 1 else "."
    level = sys.argv[2] if len(sys.argv) > 2 else level_of(d)
    out = os.path.join(d, "replay.html")
    open(out, "w", encoding="utf-8").write(build(d, level))
    print(out, "（关卡", level + "）")
