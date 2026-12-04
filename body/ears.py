# -*- coding: utf-8 -*-
"""耳朵：麦克风常驻采集 + Silero VAD 分段 → AUDIO_SEGMENT 事件（wav bytes）。

线程模型：sounddevice 回调只入内部 queue；工作线程做 VAD 状态机，
封段后打包 wav 丢进 EventBus。ASR 不在这里做（主循环做）。
"""
import io
import os
import queue
import threading
import time
import wave
from typing import Optional

import numpy as np
import sounddevice as sd

from .config import Config
from .events import EventBus, EventType
from .logutil import get_logger
from .vad import SileroVAD

log = get_logger("ears")


def resolve_input_device(cfg):
    """按 config 的名单挑输入设备（名字子串匹配，编号重启会变所以不用编号）。
    本机教训：系统默认端点（英特尔智音 44.1k）曾被强杀进程后变死寂，
    「麦克风阵列 3」（原生 16k）实测健康且灵敏。名单匹配不到 → None=系统默认。"""
    import sounddevice as sd
    if cfg.audio.input_device is not None:
        return cfg.audio.input_device
    try:
        devs = sd.query_devices()
    except Exception:
        return None
    for want in cfg.audio.input_device_names:
        for i, d in enumerate(devs):
            if d.get("max_input_channels", 0) > 0 and want in d["name"]:
                return i
    return None


class Ears:
    def __init__(self, cfg: Config, bus: EventBus):
        self.cfg = cfg
        self.bus = bus
        self._q: "queue.Queue[np.ndarray]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._stream: Optional[sd.InputStream] = None
        self._vad: Optional[SileroVAD] = None
        self._last_frame_ts = 0.0
        self._reborn = 0  # 自愈次数（睡眠唤醒后流会死）
        self._chunk = cfg.vad.chunk          # 512 样本 ≈ 32ms/帧
        self._noise_floor = 0.004            # 自适应底噪（RMS 全量程=1.0）
        self._quiet_peak = 0.0               # 静默期诊断：近窗最大RMS
        self._quiet_n = 0
        self._run_peak = 0.01                # AGC：近期峰值追踪（目标峰值≈0.3）

    # ---------- 生命周期 ----------

    def start(self):
        model_path = os.path.join(self.cfg.base_dir, self.cfg.vad.model_path)
        self._vad = SileroVAD(model_path, self.cfg.audio.sample_rate,
                              chunk=self._chunk)
        self._thread = threading.Thread(target=self._run, name="ears", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    # ---------- 主工作循环 ----------

    def _run(self):
        while not self._stop.is_set():
            try:
                self._open_stream()
                self._loop()
            except Exception as e:
                log.error("耳朵异常，5 秒后重开: %s", e)
                self._sleep(5.0)

    def _open_stream(self):
        dev = resolve_input_device(self.cfg)
        self._stream = sd.InputStream(
            samplerate=self.cfg.audio.sample_rate, channels=1, dtype="int16",
            blocksize=self._chunk, device=dev, callback=self._cb,
        )
        self._stream.start()
        try:
            dev_name = sd.query_devices(dev)["name"] if dev is not None else "默认"
        except Exception:
            dev_name = str(dev)
        log.info("耳朵已打开 (device=%s, 块=%d 样本=%.0fms)",
                 dev_name, self._chunk,
                 self._chunk / self.cfg.audio.sample_rate * 1000)

    def _cb(self, indata, frames, t, status):
        """sounddevice 音频回调：绝不能抛异常/阻塞。
        内置软件 AGC：此机麦克风采集电平极低（人声RMS仅0.004），
        自动增益 1~16 倍把信号拉到健康电平（目标峰值≈0.3），
        VAD/能量门/云端ASR 全部受益，且系统音量怎么设都无所谓。"""
        if status:
            log.debug("audio status: %s", status)
        try:
            f = indata[:, 0].astype(np.float32) / 32768.0
            peak = float(np.max(np.abs(f)))
            self._run_peak = 0.97 * self._run_peak + 0.03 * max(peak, 0.005)
            gain = min(max(0.30 / max(self._run_peak, 1e-4), 1.0), 16.0)
            blk = (f * gain * 32768.0).clip(-32768, 32767).astype(np.int16)
            self._last_frame_ts = time.time()
            self._q.put(blk)
        except Exception as e:  # 回调绝不能抛
            log.error("音频回调异常: %s", e)

    def _loop(self):
        cfg = self.cfg
        v = cfg.vad
        chunk_ms = self._chunk / cfg.audio.sample_rate * 1000  # ≈96ms
        pre_roll_n = max(1, int(v.pre_roll_ms / chunk_ms) + 1)
        ratio = v.energy_gate_ratio
        in_speech = False
        buf, pre = [], []
        speech_ms = silence_ms = 0
        last_health = time.time()

        while not self._stop.is_set():
            # 睡眠唤醒自愈：60 秒体检一次，流死了 → 抛异常触发重开
            if time.time() - last_health > 60:
                last_health = time.time()
                if self._stream is None or not self._stream.active:
                    raise RuntimeError("audio stream died (sleep/wake?)")
            try:
                blk = self._q.get(timeout=1.0)
            except queue.Empty:
                continue
            self._last_frame_ts = time.time()
            rms = float(np.sqrt(np.mean((blk.astype(np.float32) / 32768.0) ** 2)))

            if not in_speech:
                pre.append(blk)
                if len(pre) > pre_roll_n:
                    pre.pop(0)
                # 能量预门：安静（贴近底噪）时跳过神经网络，安静房间≈零推理
                if v.energy_gate and rms <= self._noise_floor * ratio:
                    self._noise_floor = 0.95 * self._noise_floor + 0.05 * rms
                    self._noise_floor = min(max(self._noise_floor, 0.0015), 0.012)
                    # 诊断：静默期若出现明显声音但没过门限，提示一次（约20秒窗口）
                    self._quiet_peak = max(self._quiet_peak, rms)
                    self._quiet_n += 1
                    if self._quiet_n >= 600:
                        if self._quiet_peak > self._noise_floor * 1.5:
                            log.info("有声音未过能量门(峰值%.4f 门限%.4f 底噪%.4f)"
                                     "——若主人刚说话没反应，请调低 vad.energy_gate_ratio",
                                     self._quiet_peak, self._noise_floor * ratio,
                                     self._noise_floor)
                        self._quiet_peak, self._quiet_n = 0.0, 0
                    continue
                p = self._vad.prob(blk)
                if p >= v.threshold_start:
                    in_speech = True
                    buf = list(pre) + [blk]
                    speech_ms, silence_ms = chunk_ms, 0.0
                    log.debug("语音开始 p=%.2f rms=%.4f", p, rms)
            else:
                # 说话中不做能量门（小音量尾音也要跟）
                p = self._vad.prob(blk)
                buf.append(blk)
                if p >= v.threshold_end:
                    speech_ms += chunk_ms
                    silence_ms = 0.0
                else:
                    silence_ms += chunk_ms
                    if (silence_ms >= v.end_silence_ms or
                            (speech_ms + silence_ms) >= v.max_segment_s * 1000):
                        self._emit(buf)
                        in_speech, buf, pre = False, [], []
                        self._vad.reset()

    def _emit(self, buf):
        pcm = np.concatenate(buf)
        dur_ms = len(pcm) / self.cfg.audio.sample_rate * 1000
        if dur_ms < self.cfg.vad.min_speech_ms:
            return  # 太短，噪声
        wav = self._to_wav(pcm)
        log.info("听到一段 %.1fs 的人声", dur_ms / 1000)
        self.bus.put(EventType.AUDIO_SEGMENT, {"wav": wav, "dur_s": round(dur_ms / 1000, 1)})

    @staticmethod
    def _to_wav(pcm: np.ndarray) -> bytes:
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(pcm.tobytes())
        return b.getvalue()

    def _sleep(self, sec: float):
        t0 = time.time()
        while not self._stop.is_set() and time.time() - t0 < sec:
            time.sleep(0.3)
