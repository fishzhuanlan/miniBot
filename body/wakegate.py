# -*- coding: utf-8 -*-
"""本地唤醒门卫：faster-whisper tiny 本地转写 + 拼音模糊匹配唤醒词。

作用：非唤醒语音不出云、不花钱、不进大脑。
- 会话窗口内：不需要门卫（直接走云端精转写）
- 窗口外：本地 tiny 转写 → 拼音匹配（小灵/小铃/小鄰…同音字全兼容）
  命中才送云端 GLM-ASR 拿高质量转写给大脑
"""
import os
import re
from typing import Optional

from .config import Config
from .logutil import get_logger

log = get_logger("wakegate")


class WakeGate:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._model = None
        self._patterns = [re.sub(r"[^a-z]", "", p.lower())
                          for p in cfg.wakegate.pinyin_patterns]

    # ---------- 懒加载（首次用时才载入，约 1s） ----------

    def _ensure_model(self):
        if self._model is not None:
            return True
        try:
            from faster_whisper import WhisperModel
            path = os.path.join(self.cfg.base_dir, self.cfg.wakegate.model_path)
            self._model = WhisperModel(path, device="cpu",
                                       compute_type="int8")
            log.info("唤醒门卫就绪 (tiny, int8)")
            return True
        except Exception as e:
            log.error("唤醒门卫加载失败，将退回全部云端转写: %s", e)
            return False

    # ---------- 对外 ----------

    def transcribe_local(self, wav: bytes) -> str:
        """本地 tiny 转写（16k wav bytes → 文本，可能同音字/繁体混杂）。
        initial_prompt 把名字喂进语言模型先验——否则 tiny 对「小灵」会幻听成
        「小脸/小李小林」甚至整句幻觉（2026-10-27 实测调参：提示词 8/8 全对）。"""
        if not self._ensure_model():
            return ""
        try:
            import io
            import numpy as np
            import wave
            with wave.open(io.BytesIO(wav), "rb") as w:
                pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
            audio = pcm.astype(np.float32) / 32768.0
            segs, _ = self._model.transcribe(
                audio, language="zh", beam_size=1,
                condition_on_previous_text=False,
                initial_prompt="名字叫小灵，唤醒词是小灵。")
            return "".join(s.text for s in segs).strip()
        except Exception as e:
            log.warning("本地转写失败: %s", e)
            return ""

    def is_wake_like(self, text: str) -> bool:
        """拼音模糊匹配：xiaoling / lingling / xiaolin 等模式在句首附近。"""
        if not text:
            return False
        from pypinyin import lazy_pinyin
        py = "".join(lazy_pinyin(text)).lower()
        head = py[:14]  # 只看句首附近（约前 7 个字，容下「小李小林」这类双读）
        return any(p in head for p in self._patterns)

    def gate(self, wav: bytes) -> Optional[str]:
        """完整门卫流程。返回本地转写文本（像唤醒）或 None（无关语音，丢弃）。"""
        text = self.transcribe_local(wav)
        if not text:
            return None
        if self.is_wake_like(text):
            log.info("门卫放行(疑似唤醒): %s", text[:30])
            return text
        log.debug("门卫拦下: %s", text[:40])
        return None
