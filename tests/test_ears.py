# -*- coding: utf-8 -*-
"""A5+ 完整听觉链路测试：VAD 自动检测你说话 → 录整句 → 智谱转写。
随时开口即可，无需抢时机。录满 3 句或 Ctrl+C 结束。
"""
import os, sys, io, wave, time, queue
import numpy as np
import sounddevice as sd
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from body.config import load_config
from body.vad import SileroVAD

SR = 16000
CHUNK = 512  # 32ms @16k，silero v5 支持


def wav_bytes(pcm: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def asr(wav: bytes, cfg) -> str:
    key = os.environ.get(cfg.asr.api_key_env, "")
    r = requests.post(
        cfg.asr.url,
        headers={"Authorization": f"Bearer {key}"},
        files={"file": ("a.wav", wav, "audio/wav")},
        data={"model": cfg.asr.model, "stream": "false"},
        timeout=cfg.asr.timeout_s,
    )
    r.raise_for_status()
    return r.json().get("text", "").strip()


def main():
    cfg = load_config()
    vad = SileroVAD(os.path.join(cfg.base_dir, cfg.vad.model_path), SR, CHUNK)
    q: "queue.Queue[np.ndarray]" = queue.Queue()
    pre_roll = []  # 预滚缓冲（触发前的块，避免吃掉句首）

    def callback(indata, frames, t, status):
        q.put(np.copy(indata[:, 0]))

    print("[test_ears] 常驻监听中——现在随便说句话试试（共 3 句）……")
    seg_done = 0
    with sd.InputStream(samplerate=SR, channels=1, dtype="int16",
                        blocksize=CHUNK, callback=callback):
        buf, in_speech, silence_ms, speech_ms = [], False, 0, 0
        while seg_done < 3:
            blk = q.get()
            p = vad.prob(blk)
            if not in_speech:
                pre_roll.append(blk)
                if len(pre_roll) > int(cfg.vad.pre_roll_ms / 32):
                    pre_roll.pop(0)
                if p >= cfg.vad.threshold_start:
                    in_speech = True
                    buf = list(pre_roll) + [blk]
                    speech_ms, silence_ms = 32, 0
            else:
                buf.append(blk)
                if p >= cfg.vad.threshold_end:
                    speech_ms += 32; silence_ms = 0
                else:
                    silence_ms += 32
                    if silence_ms >= cfg.vad.end_silence_ms or \
                       (speech_ms + silence_ms) >= cfg.vad.max_segment_s * 1000:
                        pcm = np.concatenate(buf)
                        dur = len(pcm) / SR
                        if dur * 1000 >= cfg.vad.min_speech_ms:
                            seg_done += 1
                            rms = float(np.sqrt(np.mean((pcm.astype(np.float32)/32768.0)**2)))
                            print(f"[test_ears] 第{seg_done}段: {dur:.1f}s RMS={rms:.3f} → 转写中……")
                            try:
                                text = asr(wav_bytes(pcm), cfg)
                                print(f"[test_ears] 转写: 「{text}」")
                            except Exception as e:
                                print(f"[test_ears] ASR 失败: {e}")
                        in_speech, buf, pre_roll = False, [], []
                        vad.reset()
    print("[test_ears] 完成")


if __name__ == "__main__":
    main()
