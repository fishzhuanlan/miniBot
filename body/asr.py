# -*- coding: utf-8 -*-
"""耳朵的后续：智谱 GLM-ASR 转写（纯 requests）。"""
import os
from typing import Optional

import requests

from .config import Config
from .logutil import get_logger

log = get_logger("asr")


def transcribe(wav: bytes, cfg: Config) -> str:
    """wav(16k/16bit/mono) → 文本。失败返回空串（上层忽略）。"""
    key = os.environ.get(cfg.asr.api_key_env, "")
    if not key:
        log.error("环境变量 %s 未设置，无法转写", cfg.asr.api_key_env)
        return ""
    try:
        r = requests.post(
            cfg.asr.url,
            headers={"Authorization": f"Bearer {key}"},
            files={"file": ("a.wav", wav, "audio/wav")},
            data={"model": cfg.asr.model, "stream": "false"},
            timeout=cfg.asr.timeout_s,
        )
        r.raise_for_status()
        text = (r.json().get("text") or "").strip()
        # 过滤 ASR 噪声输出（单个符号等）
        if text and len(text.replace("#", "").strip()) == 0:
            return ""
        return text
    except Exception as e:
        log.warning("ASR 失败: %s", e)
        return ""
