# -*- coding: utf-8 -*-
"""配置加载：config.yaml → 嵌套 dataclass，全部带默认值。"""
import os
from dataclasses import dataclass, field
from typing import List, Optional

import yaml

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass
class ConversationCfg:
    window_min: int = 10


@dataclass
class WakeGateCfg:
    enabled: bool = True
    model_path: str = "body/models/whisper-tiny"
    pinyin_patterns: List[str] = field(default_factory=lambda: ["xiaoling", "lingling", "xiaolin"])


@dataclass
class AudioCfg:
    sample_rate: int = 16000
    input_device: Optional[int] = None
    input_device_names: List[str] = field(default_factory=list)  # 按名字优先选输入设备
    block_ms: int = 32
    volume: float = 0.9


@dataclass
class VadCfg:
    model_path: str = "body/models/silero_vad.onnx"
    chunk: int = 512               # 此构建仅支持 512（实测 768/1024/1536 会形状报错）
    threshold_start: float = 0.45
    threshold_end: float = 0.35
    min_speech_ms: int = 300
    end_silence_ms: int = 500
    max_segment_s: int = 12
    pre_roll_ms: int = 300
    energy_gate: bool = True       # 底噪水平跳过神经网络（安静房间CPU≈0）
    energy_gate_ratio: float = 3.0  # RMS 超过底噪几倍才值得跑神经网络


@dataclass
class VoiceCfg:
    name: str = "zh-CN-XiaoyiNeural"
    rate: str = "+12%"
    pitch: str = "+10Hz"     # 升调让声音更年轻清纯
    max_speak_chars: int = 220


@dataclass
class AsrCfg:
    url: str = "https://open.bigmodel.cn/api/paas/v4/audio/transcriptions"
    model: str = "glm-asr-2512"
    api_key_env: str = "ANTHROPIC_AUTH_TOKEN"
    timeout_s: int = 20


@dataclass
class ModelsCfg:
    conversation: Optional[str] = None
    patrol: str = "glm-4.5-air"


@dataclass
class VisionCfg:
    mode: str = "describe"
    model: str = "glm-4.5v"
    url: str = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    retention_hours: int = 24


@dataclass
class HeartbeatCfg:
    interval_min: int = 15
    away_interval_min: int = 60
    suppress_in_conversation: bool = True


@dataclass
class AwayCfg:
    idle_threshold_min: int = 10


@dataclass
class NightCfg:
    start_hour: int = 23
    end_hour: int = 8
    mute_speech: bool = True


@dataclass
class BrainCfg:
    timeout_s: int = 120              # 巡逻等轻调用的超时
    timeout_conversation_s: int = 300  # 对话可执行命令/上网，耗时更长
    max_requeue: int = 1
    tools_patrol: str = "Read Write Edit Glob Grep"   # 自主巡逻：仅文件工具（沙箱）
    tools_conversation: str = ("Read Write Edit Glob Grep Bash "
                               "WebSearch WebFetch NotebookEdit")  # 对话：全能力


@dataclass
class SensesCfg:
    poll_interval_s: int = 30


@dataclass
class NotifyCfg:
    enabled: bool = True
    channel: str = "serverchan"                     # serverchan | pushplus
    token_file: str = "state/pushplus.token"        # pushplus 用（不进git）
    sendkey_file: str = "state/serverchan.sendkey"  # server酱 用（不进git）
    min_interval_s: int = 60                        # 限流：两条推送最小间隔


@dataclass
class VoiceprintCfg:
    enabled: bool = True
    model_path: str = "body/models/voiceprint/campplus_zh.onnx"
    profile_file: str = "state/voiceprint.npz"      # 主人声纹档案（不进git）
    threshold: float = 0.62                         # 余弦相似度门槛（调低更宽松）


@dataclass
class Config:
    robot_name: str = "小灵"
    wake_words: List[str] = field(default_factory=lambda: ["小灵", "小玲", "小凌", "小霖", "晓灵", "灵灵"])
    wake_match_head_chars: int = 5
    wakegate: WakeGateCfg = field(default_factory=WakeGateCfg)
    conversation: ConversationCfg = field(default_factory=ConversationCfg)
    audio: AudioCfg = field(default_factory=AudioCfg)
    vad: VadCfg = field(default_factory=VadCfg)
    voice: VoiceCfg = field(default_factory=VoiceCfg)
    asr: AsrCfg = field(default_factory=AsrCfg)
    models: ModelsCfg = field(default_factory=ModelsCfg)
    vision: VisionCfg = field(default_factory=VisionCfg)
    heartbeat: HeartbeatCfg = field(default_factory=HeartbeatCfg)
    away: AwayCfg = field(default_factory=AwayCfg)
    night: NightCfg = field(default_factory=NightCfg)
    brain: BrainCfg = field(default_factory=BrainCfg)
    senses: SensesCfg = field(default_factory=SensesCfg)
    notify: NotifyCfg = field(default_factory=NotifyCfg)
    voiceprint: VoiceprintCfg = field(default_factory=VoiceprintCfg)

    @property
    def base_dir(self) -> str:
        return BASE_DIR


def _merge(dc, data: dict):
    """把 yaml dict 合并进 dataclass 实例（只认已知字段）。"""
    if not isinstance(data, dict):
        return
    for k, v in data.items():
        if hasattr(dc, k):
            cur = getattr(dc, k)
            if hasattr(cur, "__dataclass_fields__"):
                _merge(cur, v)
            else:
                setattr(dc, k, v)


def load_config(path: str = None) -> Config:
    cfg = Config()
    path = path or os.path.join(BASE_DIR, "config.yaml")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        _merge(cfg, data)
    return cfg
