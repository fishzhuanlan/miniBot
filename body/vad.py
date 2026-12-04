# -*- coding: utf-8 -*-
"""VAD 封装：改用 sherpa-onnx 的 silero-vad 引擎（2026-10-27 换心）。

血泪史：此前直接用 onnxruntime 喂官方 silero_vad.onnx（v5），
ORT 1.16.3/1.19.2 上对真人声概率恒 0（模型文件与官方逐字节一致、
频谱正常、云端ASR能完美转写——唯独prob≈0，原因成谜）；
sherpa-onnx 自带运行时跑同一个模型文件却正常检出。
故整体换成 sherpa 的 VoiceActivityDetector，接口保持 prob(blk)+reset()。

prob() 返回二值（sherpa 内部状态机已含阈值/迟滞），消费方
（ears/enroll/mic_diag）按 >=0.45 触发、<0.35 结束的原逻辑照常工作。
"""
import numpy as np


class SileroVAD:
    def __init__(self, model_path: str, sample_rate: int = 16000,
                 chunk: int = 512):
        import sherpa_onnx
        cfg = sherpa_onnx.VadModelConfig()
        cfg.silero_vad.model = model_path
        cfg.silero_vad.threshold = 0.5      # 内部判定阈值
        cfg.silero_vad.min_speech_duration = 0.25  # 短于此不算话（防误触发）
        cfg.silero_vad.min_silence_duration = 0.5  # 句内停顿不算结束
        cfg.silero_vad.max_speech_duration = 20.0
        cfg.sample_rate = sample_rate
        self._v = sherpa_onnx.VoiceActivityDetector(
            cfg, buffer_size_in_seconds=30)
        self.chunk = chunk
        self.sample_rate = sample_rate

    def reset(self):
        self._v.reset()

    def prob(self, pcm_i16: np.ndarray) -> float:
        """喂一块音频，返回当前是否处于语音段（1.0/0.0）。
        完成的历史段直接排水丢弃——分段缓冲由消费方自己管。"""
        f = np.ascontiguousarray(pcm_i16.astype(np.float32) / 32768.0)
        self._v.accept_waveform(f)
        while not self._v.empty():
            self._v.pop()
        return 1.0 if self._v.is_speech_detected() else 0.0
