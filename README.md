# 小灵 (XiaoLing / miniBot) — 住进 Windows 笔记本的具身私人助理

耳朵=麦克风，嘴巴=扬声器，眼睛=摄像头，大脑=线上 GLM 模型，记忆=本地文件。
喊一声「小灵」它就醒来：会听、会看、会说、会干活、会定时巡逻，重启之后依然记得你。

![小灵的卡通形象](docs/avatar.png)

**它还有一副卡通形象**：屏幕右下角一朵星芒，跟着身体状态变表情——有人说话时竖起声波纹，
思考时眼睛上看、头顶冒泡泡，说话时嘴巴一张一合，夜间 23:00–08:00 闭眼打瞌睡，
平时眨眼发呆。可鼠标拖动，右键关闭，头像下挂着 GLM 套餐剩余额度（每 10 分钟刷新）。
它不侵入身体代码——只靠尾随日志推断状态，`start.bat` 启动时一起拉起（tkinter，无黑窗）。

## 项目初心

作者做本项目，是想打造一个**能干活、可视化、语音自然交互、能基于摄像头看见你的个人版私人助理**：

- **能干活**：大脑具备完整工具能力（执行命令、写并运行代码、上网查资料），对话中让它办事它就真去办
- **能记住你**：记住你的偏好、记录你日常的约定（定时提醒、习惯、日程），越用越懂你
- **有性格**：有自己的性格特征和专属语音特色（年轻活泼的声线），是个有温度的伙伴而不是冷冰冰的工具
- **只认你**：声纹模式让它**只识别主人本人**的声音——别人叫不醒它，也不浪费一分钱云端转写
- **看得见**：基于摄像头，对话中说「你看看我」它就拍照理解画面
- **有形象有状态**：可爱的卡通 logo 常驻屏幕角落，思考和静默等状态实时可见，API 可用额度随时挂在头像下提醒你

以上能力**当前均已实现**。它还不完美：偶尔存在响应慢的情况（受限于网络交互请求延迟），
后续会继续迭代改进；语音与声纹识别能力也需要进一步提升。欢迎 Issue 与 PR。

## 它能做什么

- **语音唤醒**：喊「小灵」（小玲/小凌/晓灵等谐音都认），唤醒后 10 分钟内免唤醒连续对话
- **声纹锁**：本地 CAM++ 比对，非主人的声音在身体层直接丢弃，不出云、不进大脑
- **看一眼**：对话里说「你看看我」，它拍照并理解画面内容
- **文字终端**：说话不方便时双击 `chat.bat` 打字聊天，与语音共享同一对话上下文
- **心跳巡逻**：定时醒来检查电池/网络/时间，大多数时候安静，有事才开口；每小时帮你扫一眼财经要闻
- **定时提醒**：「一小时后提醒我开会」→ 到点推送+语音播报
- **昼夜作息**：23:00–08:00 夜间静默只记录，早上简短汇报
- **记忆积累**：主人的喜好、约定、每日经历写进 memory/ 下的 Markdown，重启不失忆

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

## 系统要求

| 依赖 | 说明 |
|------|------|
| Windows 10/11 | 带麦克风、扬声器、摄像头的笔记本 |
| Python 3.10+ | 在 3.10.11 实测；Windows 商店版需用 `python -m pip` |
| [Claude Code CLI](https://claude.com/product/claude-code) | 大脑的运行载体（命令行里能跑 `claude -p` 即可） |
| 智谱开放平台账号 | [bigmodel.cn](https://open.bigmodel.cn)，大脑/转写/看图全走 GLM |
| 网络 | 大脑、语音转写、TTS 均在线；断网会自动暂停、恢复后继续 |

## 安装三步

### 1. 装依赖

```bash
git clone https://github.com/fishzhuanlan/miniBot.git
cd miniBot
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

依赖版本经过 Windows 老机器实测：`ctranslate2==4.0.0`、`faster-whisper==1.0.3`、
`numpy==1.26.4` 是能跑的组合，新版在老 VC 运行库机器上可能崩，别轻易升级。

### 2. 下载本地模型（约 105MB，一次到位，全部免费开源模型）

```bash
.venv\Scripts\python tools\download_models.py
```

脚本内置多个镜像（gh-proxy / hf-mirror / 官方源），失败自动切换；已存在的文件跳过。

| 模型 | 文件 | 大小 | 用途 |
|------|------|------|------|
| silero-vad | `body/models/silero_vad.onnx` | 2.3MB | 语音活动检测——耳朵的"有没有人在说话" |
| faster-whisper-tiny | `body/models/whisper-tiny/` | 75MB | 唤醒词本地粗转写——无关语音不出云，省钱的关键 |
| CAM++ | `body/models/voiceprint/campplus_zh.onnx` | 28MB | 声纹识别——只认主人 |

### 3. 配置密钥（大脑的钥匙）

小灵的大脑跑在 Claude Code 无头模式上，经智谱 **Anthropic 兼容端点**调用 GLM：

1. 到 [bigmodel.cn](https://open.bigmodel.cn) 注册并创建 API Key（编程套餐或按量付费均可）；
2. 安装 Claude Code CLI；
3. 把端点和密钥写进 `C:\Users\<你的用户名>\.claude\settings.json`
   （小灵启动时会自动从这里补齐环境变量，无需手动设置系统变量）：

```json
{
  "env": {
    "ANTHROPIC_BASE_URL": "https://open.bigmodel.cn/api/anthropic",
    "ANTHROPIC_AUTH_TOKEN": "你的智谱APIKey"
  }
}
```

> 等价做法：在系统环境变量里直接设 `ANTHROPIC_BASE_URL` 和 `ANTHROPIC_AUTH_TOKEN`。

云端模型分工（都在智谱侧，无需下载安装）：

| 环节 | 模型 | 计费 |
|------|------|------|
| 大脑对话/干活 | claude CLI 默认模型（GLM 旗舰） | 套餐额度或按量 |
| 心跳巡逻 | glm-4.5-air（config.yaml 可改） | 便宜档 |
| 语音转文字 | GLM-ASR | 按分钟计费；本地门卫+声纹已把无关语音拦下，仅真实对话出云 |
| 图片理解 | GLM 视觉模型（config.yaml vision 段） | 按量 |

**密钥安全**：代码与仓库里不含任何 key；密钥只存在你本机的 settings.json/环境变量里。

### 启动

```
双击 start.bat
```

控制台会实时滚动它的执行过程（听到什么、调用什么工具、思考什么——stream-json 流式日志），
屏幕右下角出现卡通形象。喊「**小灵**」开始对话。

- 说话不方便时：双击 `chat.bat` 打字（与语音共享上下文）
- 停止：双击 `stop.bat` 或关窗口（它会写完日记、道别后再退出）

### 可选：声纹建档（强烈推荐）

让小灵只认你的声音——先 `stop.bat` 停掉小灵，再：

```bash
.venv\Scripts\python tests\enroll.py
```

跟着语音提示读 8 句话（约 2 分钟，脚本会引导你变换音量/距离/语速，并自动剔除
质量差的样本）。重新 `start.bat`，日志出现「声纹锁已启用(有档案)」即生效。

## 费用模型

| 环节 | 走向 | 成本 |
|------|------|------|
| 大脑思考/看图/巡逻 | 智谱 Anthropic 兼容端点 | 套餐内或按量 |
| 语音转写 (GLM-ASR) | 智谱按分钟计费 | 本地门卫拦截无关语音，仅真实对话出云，日常≈0 |
| 唤醒词识别 / VAD / 声纹 | 全本地 | 0 |
| 语音合成 | edge-tts | 免费 |

## 隐私设计

- **memory/（记忆）、state/（声纹/会话）、snapshots/（照片）、logs/ 全部 gitignore**——你的机器人只属于你
- 非唤醒语音不出云端（本地门卫拦截）；照片阅后即焚（24h 自动清理）；声纹本地比对不外传
- 不在记忆里存密码、账号等敏感信息（人格契约明文约束）

## 已知限制与路线图

- **响应延迟**：大脑/转写/TTS 均在线，网络波动时偶尔响应慢；断网自动暂停、恢复后续跑
- **语音声纹识别**：唤醒词识别准确率、声纹在感冒/变声线等场景的鲁棒性仍需提升，后续迭代
- **音频驱动脆弱性**（Windows 老机型）：请永远用 `stop.bat` 优雅停止；强杀抓着麦克风的进程
  可能搞死 Intel 智音音频驱动，只能重启电脑恢复
- 计划中：打断对话（barge-in）、更多接入渠道、声纹持续自适应

## 致谢

[silero-vad](https://github.com/snakers4/silero-vad) ·
[faster-whisper](https://github.com/SYSTRAN/faster-whisper) ·
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)（VAD 引擎 + CAM++ 声纹）·
[edge-tts](https://github.com/rany2/edge-tts) ·
[智谱 GLM](https://open.bigmodel.cn) · [Claude Code](https://claude.com/product/claude-code)

## License

MIT
