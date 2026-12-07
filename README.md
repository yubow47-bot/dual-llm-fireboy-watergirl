# Fireboy & Watergirl · 双大模型实时合作引擎

让两个大语言模型（如 Claude、DeepSeek 等）各自扮演火娃与水娃，**实时看懂符号化地图、互相语音对话、在脑内推演配合并真实按键通关《森林冰火人》（Fireboy & Watergirl）**的开源技术工程。

> 本仓库仅包含双智能体合作架构、物理内核、符号化地图感知、思考板与回放工具源码。

---

## 核心设计

1. **原版物理内核（[kernel.py](kernel.py) / [原版数据/](原版数据/)）**
   - 基于 Box2D 复刻原版《森林冰火人》的物理步进、碰撞、机关（拉杆、按钮、箱子、滑轮吊板）与关卡数据（`forest_levels.json`）。
   - 支持按拍（每拍 5 帧 = 0.2 秒）推进与完整的状态快照/回滚，方便模型在“思考前”做分支推演。

2. **文字符号化地图与拓扑感知（[eyes.py](eyes.py) / [world.py](world.py)）**
   - 将连续的 2D 物理世界实时转换大模型可读的 ASCII/符号化地图与分块拓扑描述，标注墙体隔断、水/岩浆/毒池、机关归属与双方当前位置，不依赖视觉截屏也能精确理解空间关系。

3. **独立思考板与异步对话（[person.py](person.py) / [prompts.py](prompts.py) / [play.py](play.py) / [narrate.py](narrate.py)）**
   - 每个角色维护独立的状态：人设（[人设/](人设/)）、思考板（历史念头与当前打算）、心情（`mood`）、记忆与对话队列。
   - 说话按真实语速耗时推进，支持插话与事件驱动打断；角色只知道自己看得到的信息，必须通过对话协调分工。

4. **“想一想”推演与动作宏执行器（[imagine.py](imagine.py) / [foresee.py](foresee.py) / [macro.py](macro.py)）**
   - 大模型负责高层决策与意图选择（去哪、踩哪个按钮、拉哪个杆、是否 `WaitUntil` 守候队友）；
   - 动作宏与前瞻搜索负责具体的起跳点、路径试探与物理可行性反馈，避免模型陷入无效微操。

5. **多后端接入与逐拍回放（[models.py](models.py) / [records.py](records.py) / [render_replay.py](render_replay.py)）**
   - 支持 OpenRouter API（通过环境变量 `OPENROUTER_API_KEY` 或本地 gitignore 的 `openrouter.txt` 传入）以及本地 Claude CLI 后端。
   - 每局完整记录按键、坐标、对话与内心思考，可导出交互式 HTML 回放。

---

## 快速开始

### 1. 环境准备

- Python 3.10 – 3.13
- 安装 Box2D（Windows 可直接使用 [依赖/vendor/](依赖/vendor/) 中对应 Python 版本的 `.whl`）：

```bash
pip install 依赖/vendor/Box2D-2.3.10-cp311-cp311-win_amd64.whl
```

### 2. 运行测试与免 API 试跑

```bash
# 物理内核与双智能体架构测试
python -X utf8 test_kernel.py
python -X utf8 test_arch.py

# 使用预设解法做 Mock 流程跑通测试（不消耗 API 额度）
python -X utf8 play.py --mock --level adventure:1
```

### 3. 接入真实大模型实跑

通过环境变量传入 OpenRouter API Key（**请勿将密钥写入仓库文件**）：

```bash
# PowerShell 示例
$env:BACKEND="openrouter"
$env:OPENROUTER_API_KEY="sk-or-你的密钥"
$env:FIRE_MODEL="anthropic/claude-sonnet-4"
$env:WATER_MODEL="deepseek/deepseek-chat"
python -X utf8 play.py --level adventure:4 --max-beats 300 --max-cost 1.0
```

常用参数：
- `--level`：关卡名称（如 `adventure:1`、`adventure:4`）
- `--max-beats`：最大推进拍数（默认 `300`）
- `--max-cost`：单局 API 花费上限（美元，默认 `1.0`）
- `--resume <run_dir>`：从中断的一局目录恢复续跑

---

## 目录结构

| 路径 | 说明 |
|---|---|
| [kernel.py](kernel.py) | Box2D 游戏物理内核与机关状态机 |
| [world.py](world.py) | 世界状态包装、影子局面与事件摘要 |
| [eyes.py](eyes.py) | 文字符号化地图与拓扑通道感知 |
| [foresee.py](foresee.py) | 动作可达性推演与路径搜索 |
| [imagine.py](imagine.py) | 脑内“想一想”推演接口 |
| [macro.py](macro.py) | 角色动作宏（移动、跳跃、推箱、拉杆、守候） |
| [person.py](person.py) | 角色状态、思考板、记忆与对话队列 |
| [prompts.py](prompts.py) | 提示词组装与规则约束 |
| [models.py](models.py) | OpenRouter / Claude CLI 模型调用封装 |
| [play.py](play.py) | 双智能体主调度循环 |
| [narrate.py](narrate.py) | 局面事件自然语言叙述 |
| [records.py](records.py) | 逐拍录像、对话与思考日志记录 |
| [render_replay.py](render_replay.py) / [render_view.py](render_view.py) | 回放网页与视角渲染 |
| [人设/](人设/) | 双角色系统人设提示词 |
| [关卡/](关卡/) / [原版数据/](原版数据/) | 关卡定义、物理参数与参考解法 |
| [工具/](工具/) | 关卡提取、回归比对与诊断脚本 |
