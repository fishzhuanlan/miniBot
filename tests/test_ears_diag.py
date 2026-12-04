# -*- coding: utf-8 -*-
"""听觉链路诊断版：每秒打印人声概率与电平，VAD 触发即转写，跑 60 秒。"""
import os, sys, io, wave, time, queue
import numpy as np
import sounddevice as sd
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from body.config import load_config
from body.vad import SileroVAD

SR, CHUNK = 16000, 512


def wav_bytes(pcm):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def main():
    cfg = load_config()
    vad = SileroVAD(os.path.join(cfg.base_dir, cfg.vad.model_path), SR, CHUNK)
    q = queue.Queue()
    t_start = time.time()

    def cb(indata, frames, t, status):
        q.put(np.copy(indata[:, 0]))

    print("[diag] 监听 60 秒，请说话。每 1 秒打印 (秒, 人声概率, RMS)", flush=True)
    with sd.InputStream(samplerate=SR, channels=1, dtype="int16", blocksize=CHUNK, callback=cb):
        probs, buf, in_speech, silence_ms, speech_ms, pre = [], [], False, 0, 0, []
        last_print = 0
        while time.time() - t_start < 60:
            blk = q.get()
            p = vad.prob(blk)
            rms = float(np.sqrt(np.mean((blk.astype(np.float32)/32768.0)**2)))
            probs.append((p, rms))
            now = time.time() - t_start
            if now - last_print >= 1.0:
                last_print = now
                mx_p = max(x[0] for x in probs); mx_r = max(x[1] for x in probs)
                print(f"[diag] t={now:5.1f}s max概率={mx_p:.3f} maxRMS={mx_r:.4f}", flush=True)
                probs = []
            if not in_speech:
                pre.append(blk)
                if len(pre) > 10: pre.pop(0)
                if p >= cfg.vad.threshold_start:
                    in_speech, speech_ms, silence_ms, buf = True, 32, 0, list(pre) + [blk]
                    print(f"[diag] >>> 检测到人声开始 (p={p:.2f})", flush=True)
            else:
                buf.append(blk)
                if p >= cfg.vad.threshold_end:
                    speech_ms += 32; silence_ms = 0
                else:
                    silence_ms += 32
                    if silence_ms >= cfg.vad.end_silence_ms:
                        pcm = np.concatenate(buf)
                        dur = len(pcm)/SR
                        in_speech, buf, pre = False, [], []
                        vad.reset()
                        if dur*1000 >= cfg.vad.min_speech_ms:
                            print(f"[diag] 段完成 {dur:.1f}s → ASR……", flush=True)
                            try:
                                key = os.environ.get(cfg.asr.api_key_env, "")
                                r = requests.post(cfg.asr.url, headers={"Authorization": f"Bearer {key}"},
                                    files={"file": ("a.wav", wav_bytes(pcm), "audio/wav")},
                                    data={"model": cfg.asr.model, "stream": "false"}, timeout=20)
                                print(f"[diag] 转写: 「{r.json().get('text','')}」", flush=True)
                            except Exception as e:
                                print(f"[diag] ASR 错误: {e}", flush=True)
    print("[diag] 结束", flush=True)


if __name__ == "__main__":
    main()
