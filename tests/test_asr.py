# -*- coding: utf-8 -*-
"""A5 硬件测试：录 5 秒 → wav → 智谱 GLM-ASR 转写。"""
import os, sys, io, time, wave
import numpy as np
import sounddevice as sd
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from body.config import load_config

SR = 16000
DUR = 5
URL = "https://open.bigmodel.cn/api/paas/v4/audio/transcriptions"

def wav_bytes(pcm: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()

def main():
    cfg = load_config()
    key = os.environ.get(cfg.asr.api_key_env, "")
    if not key:
        print("[test_asr] FAIL: 环境变量里没有", cfg.asr.api_key_env)
        return
    for i in range(3, 0, -1):
        print(f"\r[test_asr] {i} 秒后开始录音，请准备说话……", end="", flush=True)
        time.sleep(1)
    print("\r[test_asr] 录音中，请说话！          ")
    rec = sd.rec(int(SR * DUR), samplerate=SR, channels=1, dtype="int16")
    sd.wait()
    pcm = rec.flatten()
    print(f"[test_asr] 录到 {len(pcm)/SR:.1f}s, RMS={np.sqrt(np.mean(pcm.astype(np.float32)**2))/32768:.4f}, 上传转写……")
    r = requests.post(
        URL,
        headers={"Authorization": f"Bearer {key}"},
        files={"file": ("a.wav", wav_bytes(pcm), "audio/wav")},
        data={"model": cfg.asr.model, "stream": "false"},
        timeout=30,
    )
    print(f"[test_asr] HTTP {r.status_code}: {r.text[:300]}")

if __name__ == "__main__":
    main()
