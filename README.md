# 小灵 (XiaoLing) — 住进 Windows 笔记本的私人助理

耳朵=麦克风，嘴巴=扬声器，眼睛=摄像头，大脑=线上 GLM 模型，记忆=本地文件。
喊一声「小灵」它就醒来：会听、会看、会说、会定时巡逻，重启之后依然记得你。

![小灵的卡通形象](docs/avatar.png?v=1.0)

**它还有一副卡通形象**：屏幕右下角一朵 Claude 风格的星芒，跟着身体状态变表情——
有人说话时竖起声波纹，思考时眼睛上看、头顶冒泡泡，说话时嘴巴一张一合，
夜间 23:00–08:00 闭眼打瞌睡，平时眨眼发呆。可以用鼠标拖着挪位置，右键关闭。
头像下面还挂着 GLM 套餐剩余额度。它完全不侵入身体代码——只靠尾随日志
推断状态，`start.bat` 启动时一起拉起（`avatar.py`，tkinter，无黑窗）。

```
        ┌─────────────────── 身体（Python 单进程）───────────────────┐
        │  耳朵线程          嘴巴线程         感官线程        调度线程   │
        │  采集+VAD分段      TTS队列播放      电池/网络/闲置   心跳/昼夜/提醒│
        └──────────────────────┬────────────────────────────────────┘
                       事件优先级队列
                               │
        ┌──────────────────────┴─────────────────────┐
        │  大脑：claude -p 无头模式（stream-json 流式）    │
        │  启动即读 CLAUDE.md 人格契约；按事件回答/行动      │
        │  记忆：memory/ 下的 Markdown（索引+身份+主人+日志）│
        └─────────────────────────────────────────────┘
```

## 它能做什么

- **语音唤醒**：喊「小灵」（小玲/小凌/晓灵等谐音都认），唤醒后 10 分钟内免唤醒连续对话
- **声纹锁**：只认主人一个人的声音。本地 CAM++ 比对，别人叫不醒它，也浪费不了一分钱云端转写
- **看一眼**：对话里说「你看看我」，它拍照并理解画面内容
- **文字终端**：说话不方便时 `chat.bat` 打字聊天，与语音共享同一个对话上下文
- **心跳巡逻**：定时醒来检查电池/网络/时间，大多数时候安静，有事才开口；每小时帮你扫一眼财经要闻
- **定时提醒**：「一小时后提醒我开会」→ 到点微信推送+语音播报
- **昼夜作息**：23:00–08:00 夜间静默只记录，早上简短汇报
- **记忆积累**：主人的喜好、约定、每日经历都写进 memory/，越用越懂你

## 快速开始（Windows 10/11，Python 3.10+）

```bash
git clone <本仓库> && cd minibot
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
.venv\Scripts\python tools\download_models.py   # 下载三个本地模型(约105MB)
```

配置大脑（二选一）：

1. 本机已装 Claude Code CLI 并登录智谱 Anthropic 兼容端点（`ANTHROPIC_BASE_URL` 指向 bigmodel.cn/api/anthropic）——小灵启动时会自动从 `~/.claude/settings.json` 补齐环境变量；
2. 或自行设好 `ANTHROPIC_BASE_URL` 与 `ANTHROPIC_AUTH_TOKEN` 两个环境变量。

然后：

```
双击 start.bat        # 它会打招呼
喊「小灵」开始说话     # 唤醒后 10 分钟免唤醒
```

可选（强烈推荐）：**声纹建档**，让它只认你的声音——先 `stop.bat` 停掉小灵，再：

```bash
.venv\Scripts\python tests\enroll.py   # 跟着语音提示读 8 句话，约 2 分钟
```

重新 `start.bat`，日志出现「声纹锁已启用(有档案)」即生效。

## 费用模型

| 环节 | 走向 | 成本 |
|------|------|------|
| 大脑思考/看图/巡逻 | claude 套餐额度（智谱 Anthropic 兼容端点） | 套餐内 |
| 语音转写 (GLM-ASR) | 智谱按分钟计费 | 本地唤醒门卫拦掉无关语音，仅真实对话出云 |
| 唤醒词识别 / VAD / 声纹 | 全本地 | 0 |
| 语音合成 | edge-tts | 免费 |

## 隐私设计

- **密钥只走环境变量**，代码与仓库里没有任何 key
- **memory/（记忆）、state/（声纹/会话）、snapshots/（照片）、logs/ 全部 gitignore**——你的机器人只属于你
- 非唤醒语音不出云端（本地门卫拦截）；照片阅后即焚（24h 自动清理）；声纹本地比对不外传

## 已知坑（Windows 老机器）

- `ctranslate2==4.0.0` / `faster-whisper==1.0.3` / `numpy==1.26.4` 是实测可用的版本组合，老 VC 运行库机器上升级这些会崩，别轻易动
- VAD 必须走 sherpa-onnx 引擎（`body/vad.py`）：裸 onnxruntime 跑 silero v5 在部分机器上对真人声恒返回 0
- 停止小灵请用 `stop.bat`（优雅退出）；强杀抓着麦克风的进程可能搞死 Intel 智音音频驱动，只能重启电脑救

## 致谢

[silero-vad](https://github.com/snakers4/silero-vad) ·
[faster-whisper](https://github.com/SYSTRAN/faster-whisper) ·
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)（VAD引擎 + CAM++声纹）·
[edge-tts](https://github.com/rany2/edge-tts) ·
[智谱 GLM](https://open.bigmodel.cn)

## License

MIT
