"""调模型：走 OpenRouter，密钥放 openrouter.txt（已 gitignore）。

线程只做网络请求和写日志（加锁）；给模型看的提示都在主线程里先拍好（prompts.py），线程不碰局面。
"""
import base64
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from common import HERE, NAME, read

MODEL = {"fire": os.environ.get("FIRE_MODEL", "z-ai/glm-5.3-flash"),           # 2026-11-22 保姆病实测后换的（tools/nanny_test.py：
         "water": os.environ.get("WATER_MODEL", "deepseek/deepseek-v4.1-flash-1017")}  # 中档 Haiku 12/24、GLM 5–6/23、DeepSeek 2–3/24），
# 冒险 4 的 124717、160503 两局就是这个搭配；默认值当时没跟着改，2026-11-27 那局就照旧默认跑成了两边 Haiku。
# 第 18–23 局两边 Haiku 5.5，第 17 局及以前火 Haiku、水 DeepSeek。
BRAIN_TOKENS = int(os.environ.get("MAX_TOKENS", "48000"))      # 脑：开思考，额度给足（中档规划一次要 1–3 万）
BRAIN_REASONING = {"fire": os.environ.get("FIRE_REASONING", "medium"),   # 两边同一档。第 17 局后改过高档（当时脑子要自己排
                   "water": os.environ.get("WATER_REASONING", "medium")}  # 路线），第 18 局起找路归身体；2026-11-22 改回中档：
# 高档没治好保姆病（tools/nanny_test.py：Haiku 高档 11/24、中档 12/24），GLM-5.3-Flash 高档一次中位想 1.8 万字
# OpenRouter 默认按价钱挑服务商（常挑到 fp4 量化的便宜家，每秒约 200 字）；throughput = 挑出字最快的，
# latency = 挑首字最快的，空 = OpenRouter 默认。实测 DeepSeek V4.1 Flash：默认 200 字/秒，按吞吐（BaseTen）
# 约 1100 字/秒、但价钱是官方的 2–4 倍；GLM-5.3-Flash 三种都在 125–260 字/秒（tools 外的一次实测，2026-11-22）
DREAM_ROUNDS = int(os.environ.get("DREAM_ROUNDS", "3"))   # 一个念头里最多想几回“想一想”（看了结果再回）
PAUSE_DREAM_ROUNDS = int(os.environ.get("PAUSE_DREAM_ROUNDS", "6"))   # 停下来想（进门、死了、重来）时：时间本来停着，多想几回
FAIL_STOP = int(os.environ.get("FAIL_STOP", "4"))   # 模型调用连着失败这么多次就停局（额度没了、密钥错了会一直失败，空跑整局数据全是废的）
PROVIDER_SORT = os.environ.get("PROVIDER_SORT", "price")     # 2026-11-22 用户定：按价格（慢就慢，游戏时间不受影响）
MODEL_TEMPERATURE = float(os.environ.get("MODEL_TEMPERATURE", "0.4"))   # 精密解谜配合优先稳定性，支持环境变量覆盖
# 走哪条路：claude = 用户的 Claude 订阅（本机 Claude Code 无界面模式，`claude -p`），openrouter = 按 API 付费。
# 2026-12-02 用户定：试架构阶段两边都用 Haiku 走订阅；架构跑通了再 BACKEND=openrouter 换回火 GLM、水 DeepSeek。
BACKEND = os.environ.get("BACKEND", "claude")
CLAUDE_MODEL = {"fire": os.environ.get("FIRE_CLAUDE_MODEL", "haiku"),
                "water": os.environ.get("WATER_CLAUDE_MODEL", "haiku")}
CLAUDE_EXE = os.environ.get("CLAUDE_EXE") or os.path.join(
    os.environ.get("APPDATA", ""), "npm", "node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe")
CLAUDE_TIMEOUT = int(os.environ.get("CLAUDE_TIMEOUT", "600"))
# 订阅额度用完的说法（撞上 5 小时 / 每周上限）：再问也一样，停局
LIMIT_HINTS = ("usage limit", "rate limit", "hit your limit", "limit reached", "out of extra usage", "credit balance",
               "5-hour limit", "5 hour limit", "out of usage credits")


def http_json(url, headers, body):
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {**headers, "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())


def openrouter_key():
    k = os.environ.get("OPENROUTER_API_KEY")
    if k:
        return k.strip()
    m = re.search(r"sk-or-[A-Za-z0-9_\-]+", read(os.path.join(HERE, "openrouter.txt")))
    if not m:
        raise RuntimeError("没找到 OpenRouter key")
    return m.group(0)


def parse_json(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
        return d if isinstance(d, dict) else None
    except Exception:
        return None


class Models:
    """mock：自测用的假大脑 mock(who, run, mode, round_i) → dict；None = 真调模型。
    prompts_path：每次喂给模型的全文写到哪；emit：往屏幕和 live.txt 打一行。"""

    def __init__(self, mock=None, prompts_path=None, emit=print):
        self.mock = mock
        self.prompts_path = prompts_path
        self.emit = emit
        self.run = None                    # 假大脑要看局面（play.Run 建好后填上）
        self.pool = ThreadPoolExecutor(8)               # 两个脑子 + 作废了还在后台跑的念头
        self.lock = threading.Lock()
        self.calls = []                    # 每次调用的原始输出和思考（responses.jsonl）
        self.bad = 0                       # 回话看不懂的次数
        self.fatal = None                  # 调用出了停局的错（401/402，或某人连着失败 FAIL_STOP 次）：写明原因，play 见到就停
        self.fail_streak = {}              # 每人连续失败次数（她成功一次清零；分开数：一边一直失败、另一边偶尔成功也得停）

    def _post(self, body):
        return http_json("https://openrouter.ai/api/v1/chat/completions",
                         {"authorization": "Bearer " + openrouter_key(), "x-title": "fireice"}, body)

    @staticmethod
    def first_messages(system, user, image=None, history=None):
        content = user
        if image:
            with open(image, "rb") as fh:
                b64 = base64.b64encode(fh.read()).decode()
            content = [{"type": "text", "text": user},
                       {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]
        msgs = [{"role": "system", "content": system}]
        if history:
            msgs.extend({"role": m["role"], "content": m["content"]} for m in history)
        msgs.append({"role": "user", "content": content})
        return msgs

    @staticmethod
    def claude_input(messages):
        """OpenAI 式的 messages → (系统提示, 一条用户消息的 content 块)。
        无界面模式一次只收一条用户消息：前面几轮（对话记忆、想一想之前的回话）照原文摊平成文字放在前面，图都附在最后。"""
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        rest = [m for m in messages if m["role"] != "system"]
        texts, images = [], []
        for m in rest:
            parts = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
            txt = "\n".join(p["text"] for p in parts if p.get("type") == "text")
            for p in parts:
                if p.get("type") == "image_url":
                    url = p["image_url"]["url"]
                    images.append(url.split(",", 1)[1])
            texts.append((m["role"], txt))
        if len(texts) == 1:
            body = texts[0][1]
        else:
            lines = ["【前面的来回】（照原文；你那几回的回话也在里面）"]
            for role, txt in texts[:-1]:
                lines.append(("—— 你看到的：\n" if role == "user" else "—— 你回的：\n") + txt)
            lines.append("【现在】\n" + texts[-1][1])
            body = "\n\n".join(lines)
        content = [{"type": "text", "text": body}]
        content += [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b}}
                    for b in images[-1:]]          # 只附最新一张图（旧图对眼下没用，还占额度）
        return system, content

    def call_claude(self, who, messages, mode, t=0):
        """走订阅：本机 claude.exe 无界面模式问一次。不开工具、不读设置和 CLAUDE.md、不连 MCP，在空目录里跑。"""
        t_start = time.time()
        system, content = self.claude_input(messages)
        work = os.path.join(tempfile.gettempdir(), "fireice_brain")
        os.makedirs(work, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", suffix=".txt", dir=work, delete=False, encoding="utf-8") as f:
            f.write(system)
            sys_file = f.name
        effort = BRAIN_REASONING.get(who) or "medium"
        cmd = [CLAUDE_EXE, "-p", "--model", CLAUDE_MODEL[who], "--system-prompt-file", sys_file,
               "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands",
               "--setting-sources", "", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
        if effort in ("low", "medium", "high", "xhigh", "max"):
            cmd += ["--effort", effort]
        env = {**os.environ, "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(BRAIN_TOKENS)}
        line = json.dumps({"type": "user", "message": {"role": "user", "content": content}}, ensure_ascii=False)
        try:
            p = subprocess.run(cmd, input=line + "\n", capture_output=True, text=True, encoding="utf-8",
                               errors="replace", cwd=work, env=env, timeout=CLAUDE_TIMEOUT)
        finally:
            try:
                os.remove(sys_file)
            except OSError:
                pass
        result, thinking, text = None, [], []
        for ln in p.stdout.splitlines():
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if d.get("type") == "assistant":
                for c in d.get("message", {}).get("content", []):
                    if c.get("type") == "thinking" and c.get("thinking"):
                        thinking.append(c["thinking"])
                    elif c.get("type") == "text":
                        text.append(c.get("text") or "")
            elif d.get("type") == "result":
                result = d
        err = (p.stderr or "")[-400:]
        if result is None or result.get("is_error") or p.returncode != 0:
            why = (result or {}).get("result") or err or f"退出码 {p.returncode}"
            with self.lock:
                if not self.fatal:
                    if any(h in str(why).lower() for h in LIMIT_HINTS):
                        self.fatal = f"订阅额度：{str(why)[:200]}"
                    else:
                        self.fatal = f"Claude 订阅调用失败：{str(why)[:200]}"
            raise RuntimeError(f"claude -p 失败：{str(why)[:300]}")
        out = result.get("result") or "".join(text)
        if not out.strip():
            self.emit(f"  ⚠ {NAME[who]} 的脑子没回话（{result.get('stop_reason')}）")
        usage = dict(result.get("usage") or {})
        usage["list_cost"] = result.get("total_cost_usd")      # 按 API 价折算的，订阅不真花钱，不进 cost()
        with self.lock:
            self.fail_streak[who] = 0
            self.calls.append({"t": t, "who": who, "mode": mode, "model": CLAUDE_MODEL[who], "provider": "claude-subscription",
                               "sec": round(time.time() - t_start, 1), "usage": usage,
                               "content": out, "reasoning": "\n".join(thinking) or None})
        return out

    def call(self, who, messages, mode, t=0):
        if self.fatal:
            raise RuntimeError(f"模型调用已停止：{self.fatal}")
        if BACKEND == "claude":
            return self.call_claude(who, messages, mode, t)
        t_start = time.time()
        body = {"model": MODEL[who], "temperature": MODEL_TEMPERATURE, "messages": messages}
        if PROVIDER_SORT:
            body["provider"] = {"sort": PROVIDER_SORT}
        body["max_tokens"] = BRAIN_TOKENS
        r = BRAIN_REASONING.get(who)
        body["reasoning"] = ({"enabled": False} if r == "off" else {"enabled": True} if r == "on"
                             else {"effort": r} if r else {"enabled": False})
        try:
            d = self._post(body)
            msg = d["choices"][0]["message"]
            # 想满了额度、正文空着回来：如实记下（不再悄悄关掉思考重问——那会丢掉她想了半天的结果）
            if not (msg.get("content") or "").strip():
                self.emit(f"  ⚠ {NAME[who]} 的脑子没回话"
                          f"（{d['choices'][0].get('finish_reason')}，想到了额度上限？）")
        except urllib.error.HTTPError as e:
            text = e.read().decode('utf-8', 'replace')
            if e.code in (401, 402):           # 密钥错、额度没了：再问也一样（403 可能是单次审核拦了，照普通失败数）
                with self.lock:
                    if not self.fatal:
                        self.fatal = f"HTTP {e.code}: {text[:200]}"
            raise RuntimeError(f"HTTP {e.code}: {text[:300]}")
        if "error" in d:
            raise RuntimeError(str(d["error"])[:300])
        with self.lock:
            self.fail_streak[who] = 0
            self.calls.append({"t": t, "who": who, "mode": mode, "model": d.get("model", MODEL[who]),
                               "provider": d.get("provider"),
                               "sec": round(time.time() - t_start, 1), "usage": d.get("usage"),
                               "content": msg.get("content"), "reasoning": msg.get("reasoning")})
        return msg.get("content") or ""

    def log_prompt(self, rec):
        if self.prompts_path:
            with self.lock, open(self.prompts_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _once(self, who, messages, mode, t):
        """问一次（看不懂再问一次）：返回 (解析好的 JSON, 原文) 或 (None, None)。"""
        for _ in range(2):
            try:
                raw = self.call(who, messages, mode, t)
                d = parse_json(raw)
            except Exception as e:
                self.emit(f"  调用失败 {who} {mode} {e}")
                d = raw = None
                with self.lock:
                    n = self.fail_streak[who] = self.fail_streak.get(who, 0) + 1
                    if not self.fatal and n >= FAIL_STOP:
                        self.fatal = f"{NAME[who]} 连续 {n} 次调用失败，最后一次：{str(e)[:200]}"
                if self.fatal:
                    return None, None
            if isinstance(d, dict):
                return d, raw
        return None, None

    def ask(self, who, mode, prompt, t, round_i=0, dream=None, dream_rounds=DREAM_ROUNDS, history=None):
        """prompt = (system, user, 图)：主线程里拍好的。返回解析好的 JSON（看不懂两次就是 {"bad": True}）。
        dream(imagine) → [(问的, 答的)]：想一想。回话里写了 imagine，就在这个念头里把结果告诉她、让她看完再回一次
        （最多 dream_rounds 回），最后那份才算数。想过的记在回话的 "dreamed" 里。"""
        system, user, image = prompt
        self.log_prompt({"t": t, "who": who, "mode": mode, "system": system, "user": user,
                         **({"history_turns": len(history) // 2} if history else {}),
                         **({"image": os.path.basename(image)} if image else {})})
        if self.mock:
            return self.mock(who, self.run, mode, round_i)
        messages = self.first_messages(system, user, image, history=history)
        dreamed = []
        for r in range(dream_rounds + 1):
            d, raw = self._once(who, messages, mode, t)
            if d is None:
                with self.lock:
                    self.bad += 1
                return {"bad": True, "dreamed": dreamed}   # 没看懂：身体接着做排着的，脑子沿用旧打算
            try:
                qa = dream(d.get("imagine")) if dream and r < dream_rounds else []
            except Exception as e:                      # 推演出错不能把整局带崩：当没想成，照实告诉她
                self.emit(f"  想一想出错 {who} {type(e).__name__}: {e}")
                qa = [("（想一想）", "想一想这回出错了，没算出来；照你自己的判断定。")]
            if not qa:
                d["dreamed"] = dreamed
                return d
            dreamed += [{"q": q, "a": a, "round": r + 1} for q, a in qa]
            left = dream_rounds - r - 1
            follow = ("【你刚才想的】（在脑子里照你想的过了一遍；游戏没往前走，还是这个念头开始那一刻）\n"
                      + "\n\n".join(a for _q, a in qa)
                      + "\n\n刚才那份回话不算数。看完再回一次完整的 JSON（plan、steps、board、say、mood、again 照原来的写法，"
                      + "steps 还是【试一下】里的编号），这一份才算数。"
                      + (f"还想再想就再写 imagine（这个念头里还能再想 {left} 回）；不写 imagine 就是想好了。" if left
                         else "这个念头里不能再想了，这回别写 imagine。"))
            messages = messages + [{"role": "assistant", "content": raw}, {"role": "user", "content": follow}]
            self.log_prompt({"t": t, "who": who, "mode": mode + "+想一想", "round": r + 1, "user": follow})
        d["dreamed"] = dreamed
        return d

    def submit(self, who, mode, prompt, t, round_i=0, dream=None, dream_rounds=DREAM_ROUNDS, history=None):
        return self.pool.submit(self.ask, who, mode, prompt, t, round_i, dream, dream_rounds, history)

    def cost(self):
        return sum((c.get("usage") or {}).get("cost") or 0 for c in list(self.calls))

    def list_cost(self):
        """走订阅时按 API 价折算的花费（不真花钱，只看用了多少额度）。"""
        return sum((c.get("usage") or {}).get("list_cost") or 0 for c in list(self.calls))

    @staticmethod
    def label(who):
        return f"订阅 {CLAUDE_MODEL[who]}" if BACKEND == "claude" else MODEL[who]

    def shutdown(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
