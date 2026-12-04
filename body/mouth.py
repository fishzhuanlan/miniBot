# -*- coding: utf-8 -*-
"""嘴巴：edge-tts 合成（mp3）→ miniaudio 解码 → sounddevice 播放。

独立线程消费说话队列；夜间模式直接丢弃（身体层双保险）。
合成失败重试 2 次后跳过并响一声本地提示音（不走网络）。
"""
import asyncio
import os
import queue
import re
import threading
import time
from typing import Optional

import miniaudio
import numpy as np
import sounddevice as sd

from .config import Config
from .logutil import get_logger

log = get_logger("mouth")

# markdown 符号朗读前剥掉
_MD_STRIP = re.compile(r"[*#`>~\-]+|\|")


class Mouth:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._q: "queue.Queue[Optional[str]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._night = False
        self._muted = False
        self._busy = False  # 取走文本→播放完成的窗口期

    # ---------- 对外接口 ----------

    def start(self):
        self._thread = threading.Thread(target=self._run, name="mouth", daemon=True)
        self._thread.start()

    def say(self, text: str):
        """入队即返回；夜间/静音时丢弃。"""
        if not text or not text.strip():
            return
        if self._night or self._muted:
            log.info("夜间静音，丢弃说话: %s", text[:40])
            return
        self._q.put(text)

    def set_night(self, night: bool):
        self._night = night

    def mute(self, on: bool):
        self._muted = on

    def interrupt(self):
        """打断当前播放（barge-in 预留）。"""
        try:
            sd.stop()
        except Exception:
            pass

    def wait_idle(self, timeout: float = 30):
        """等说话真正播完（合成+播放期间 _busy 为 True）。"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self._q.empty() and not self._busy:
                return True
            time.sleep(0.3)
        return False

    def busy(self) -> bool:
        """是否正在合成/播放。耳朵据此丢弃同期拾音段——AEC 不完美，
        小灵自己的声音混进来的段做声纹相似度会跳水（实测 0.44 被误拒）。"""
        return self._busy or not self._q.empty()

    # ---------- 内部 ----------

    def _run(self):
        while True:
            text = self._q.get()
            if text is None:
                break
            self._busy = True
            try:
                self._speak(text)
            except Exception as e:
                log.error("说话失败(%s): %s", text[:30], e)
            finally:
                self._busy = False

    def _speak(self, text: str):
        text = self._clean(text)
        if not text:
            return
        log.info("小灵说: %s", text[:80])
        mp3 = self._synth(text)
        if mp3 is None:
            self._speak_local(text)  # edge-tts 不可用 → Windows 本地嗓音兜底
            return
        # 注意: miniaudio.decode 默认输出 44.1kHz 双声道，交错数据当单声道播会
        # 导致语速/音高减半、声音发糊 —— 必须显式 nchannels=1
        decoded = miniaudio.decode(mp3, nchannels=1,
                                   output_format=miniaudio.SampleFormat.SIGNED16)
        pcm = np.frombuffer(decoded.samples, dtype=np.int16).astype(np.float32)
        pcm *= self.cfg.audio.volume
        pcm = np.clip(pcm, -32768, 32767).astype(np.int16)
        sd.play(pcm, decoded.sample_rate)
        sd.wait()

    def _speak_local(self, text: str):
        """兜底嗓音：Windows 自带 System.Speech（离线、音质朴素但永远可用）。
        edge-tts 被微软风控 403 时自动降级到这里，小灵不会哑。"""
        import subprocess
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Add-Type -AssemblyName System.Speech;"
                 "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                 "foreach($v in 'Microsoft Huihui Desktop',"
                 "'Microsoft Yaoyao Desktop','Microsoft Kangkang Desktop')"
                 "{ try{ $s.SelectVoice($v); break }catch{} };"
                 "$s.Rate = 2; $s.Volume = 90;"
                 "$s.Speak($env:XLING_TEXT)"],
                env={**os.environ, "XLING_TEXT": text},
                timeout=60, check=False,
            )
            log.info("已用本地嗓音兜底: %s", text[:40])
        except Exception as e:
            log.error("本地兜底嗓音也失败: %s", e)
            self._beep()

    def _synth(self, text: str, retries: int = 2) -> Optional[bytes]:
        import edge_tts
        v = self.cfg.voice
        for attempt in range(retries + 1):
            try:
                return asyncio.run(self._synth_async(text, v.name, v.rate, v.pitch))
            except Exception as e:
                wait = 1.0 * (attempt + 1)
                log.warning("edge-tts 第%d次失败(%s)，%.1fs 后重试", attempt + 1, e, wait)
                time.sleep(wait)
        return None

    @staticmethod
    async def _synth_async(text: str, voice: str, rate: str, pitch: str) -> bytes:
        import edge_tts
        com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
        buf = bytearray()
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)

    def _clean(self, text: str) -> str:
        text = text.strip()
        # 剥协议标签行
        text = re.sub(r"^【[^】]{0,8}】\s*", "", text)
        # 剥代码围栏与 markdown 符号
        text = re.sub(r"```[\s\S]*?```", "（代码我就不念了）", text)
        text = _MD_STRIP.sub(" ", text)
        text = re.sub(r"\s+", " ", text).strip()
        # 超长截断
        limit = self.cfg.voice.max_speak_chars
        if len(text) > limit:
            text = text[:limit] + "……就先说这些。"
        return text

    @staticmethod
    def _beep():
        """本地提示音（880Hz, 150ms），TTS 不可用时用。"""
        try:
            sr = 16000
            t = np.linspace(0, 0.15, int(sr * 0.15), False)
            tone = (0.25 * np.sin(2 * np.pi * 880 * t) * 32767).astype(np.int16)
            sd.play(tone, sr)
            sd.wait()
        except Exception:
            pass

    def stop(self, drain: bool = True):
        if drain:
            self.wait_idle()
        self._q.put(None)
