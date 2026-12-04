# -*- coding: utf-8 -*-
"""声纹识别：只有主人能唤醒小灵。

- 模型: CAM++ 中文声纹 (sherpa-onnx, 本地CPU, 192维向量)
- 建档: state/voiceprint.npz 存主人声纹（多条取均值，归一化）
- 验证: 余弦相似度 ≥ threshold 视为主人；不通过则身体层丢弃，大脑根本不收到
"""
import io
import os
import wave
from typing import Optional, Tuple

import numpy as np

from .config import Config
from .logutil import get_logger

log = get_logger("voiceprint")


def wav_to_float32(wav: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(wav), "rb") as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return pcm.astype(np.float32) / 32768.0


class Voiceprint:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._ext = None
        self._profile: Optional[np.ndarray] = None

    # ---------- 模型与档案 ----------

    def _ensure_model(self) -> bool:
        if self._ext is not None:
            return True
        try:
            import sherpa_onnx
            mc = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=os.path.join(self.cfg.base_dir, self.cfg.voiceprint.model_path),
                num_threads=1, provider="cpu",
            )
            self._ext = sherpa_onnx.SpeakerEmbeddingExtractor(mc)
            return True
        except Exception as e:
            log.error("声纹模型加载失败: %s", e)
            return False

    def _profile_path(self) -> str:
        return os.path.join(self.cfg.base_dir, self.cfg.voiceprint.profile_file)

    def has_profile(self) -> bool:
        if self._profile is not None:
            return True
        p = self._profile_path()
        if not os.path.exists(p):
            return False
        try:
            emb = np.load(p)["emb"]
            self._profile = (emb[None, :] if emb.ndim == 1
                             else emb)  # 兼容旧版均值档案(1维)
            return True
        except Exception as e:
            log.warning("声纹档案损坏: %s", e)
            return False

    # ---------- 对外 ----------

    def embed(self, wav: bytes) -> Optional[np.ndarray]:
        """wav(16k/16bit/mono) → 192维归一化向量。"""
        if not self._ensure_model():
            return None
        try:
            audio = wav_to_float32(wav)
            if len(audio) < 16000 * 1.0:  # 少于1秒不稳定
                return None
            s = self._ext.create_stream()
            s.accept_waveform(16000, audio)
            emb = np.array(self._ext.compute(s))
            return emb / (np.linalg.norm(emb) + 1e-9)
        except Exception as e:
            log.warning("声纹提取失败: %s", e)
            return None

    def save_profile(self, embeddings: list) -> bool:
        """存全部归一化向量（N×192）。验证用最佳匹配——单一均值档案扛不住
        主人换姿势/音量（实测同主人相似度可在 0.11~0.45 间波动），
        多条件建档+max匹配能把下限拉起来。"""
        embs = [e / (np.linalg.norm(e) + 1e-9) for e in embeddings]
        self._profile = np.stack(embs)  # (N,192)
        p = self._profile_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        np.savez(p, emb=self._profile, count=len(embs))
        log.info("声纹档案已保存(%d条样本)", len(embs))
        return True

    def verify(self, wav: bytes) -> Tuple[bool, float]:
        """返回 (是主人?, 相似度)。无档案/失败时放行。
        相似度 = 与档案中所有样本余弦的最大值（最佳条件匹配）。"""
        if not self.has_profile():
            return True, 1.0  # 未建档=不设防
        emb = self.embed(wav)
        if emb is None:
            return True, 1.0  # 提取失败不误杀（比如太短），交给上层处理
        sims = self._profile @ emb  # (N,)
        sim = float(np.max(sims))
        thr = self.cfg.voiceprint.threshold
        ok = sim >= thr
        if not ok:
            log.info("声纹不匹配 sim=%.3f < %.3f，忽略这段话", sim, thr)
        return ok, sim
