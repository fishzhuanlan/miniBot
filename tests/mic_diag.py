# -*- coding: utf-8 -*-
"""麦克风一次性诊断：连续说几秒话，对比 原始/AGC 两路音频的
电平、Silero VAD 概率、云端 ASR 转写，定位"建档听不到人声"的根因。"""
import io
import os
import queue
import sys
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import sounddevice as sd

from body.config import load_config
from body.envboot import ensure_env

ensure_env()  # 云端 ASR 需要 ANTHROPIC_AUTH_TOKEN

from body.asr import transcribe  # noqa: E402
from body.logutil import get_logger  # noqa: E402
from body.mouth import Mouth  # noqa: E402
from body.vad import SileroVAD  # noqa: E402

log = get_logger("micdiag")

DUR_S = 14          # 录音时长


def wav_bytes(pcm: np.ndarray) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(pcm.tobytes())
    return b.getvalue()


def main():
    cfg = load_config()
    mouth = Mouth(cfg)
    mouth.start()
    mouth.say("诊断开始。等我两秒，然后请连续从一数到二十五，中间不要停。")
    mouth.wait_idle(30)
    time.sleep(2.0)  # 给主人反应时间

    vad_agc = SileroVAD(os.path.join(cfg.base_dir, cfg.vad.model_path), 16000, 512)
    vad_raw = SileroVAD(os.path.join(cfg.base_dir, cfg.vad.model_path), 16000, 512)
    q: "queue.Queue" = queue.Queue()
    run_peak = [0.01]

    def cb(indata, frames, t, status):
        f = indata[:, 0].astype(np.float32) / 32768.0
        peak = float(np.max(np.abs(f)))
        run_peak[0] = 0.97 * run_peak[0] + 0.03 * max(peak, 0.005)
        gain = min(max(0.30 / max(run_peak[0], 1e-4), 1.0), 16.0)
        blk = (f * gain * 32768.0).clip(-32768, 32767).astype(np.int16)
        q.put((np.copy(indata[:, 0]), blk))

    print("=== 开始录音，请说话 ===", flush=True)
    raw_all, agc_all = [], []
    p_agc_all, p_raw_all = [], []
    t0 = time.time()
    t_sec = t0
    sec = {"rawpk": 0.0, "pagc": 0.0, "praw": 0.0, "clip": 0, "gain": 0.0}
    with sd.InputStream(samplerate=16000, channels=1, dtype="int16",
                        blocksize=512, callback=cb):
        while time.time() - t0 < DUR_S:
            try:
                raw, agc = q.get(timeout=0.5)
            except queue.Empty:
                continue
            pa = vad_agc.prob(agc)
            pr = vad_raw.prob(raw)
            raw_all.append(raw); agc_all.append(agc)
            p_agc_all.append(pa); p_raw_all.append(pr)
            gain = min(max(0.30 / max(run_peak[0], 1e-4), 1.0), 16.0)
            sec["rawpk"] = max(sec["rawpk"], float(np.max(np.abs(raw))) / 32768.0)
            sec["pagc"] = max(sec["pagc"], pa)
            sec["praw"] = max(sec["praw"], pr)
            sec["gain"] = max(sec["gain"], gain)
            sec["clip"] += int(np.max(np.abs(agc)) >= 32767)
            if time.time() - t_sec >= 1.0:
                n = int(t_sec - t0) + 1
                print(f"第{n:2d}秒: 原始峰值={sec['rawpk']:.4f} 增益≤{sec['gain']:.1f}x "
                      f"削顶块={sec['clip']} | VAD概率 原始路最高={sec['praw']:.2f} "
                      f"AGC路最高={sec['pagc']:.2f}", flush=True)
                sec = {"rawpk": 0.0, "pagc": 0.0, "praw": 0.0, "clip": 0, "gain": 0.0}
                t_sec = time.time()

    mouth.say("好了，谢谢配合。")
    mouth.wait_idle(15)
    mouth.stop(drain=False)

    raw_pcm, agc_pcm = np.concatenate(raw_all), np.concatenate(agc_all)
    with open("logs/diag_raw.wav", "wb") as f:
        f.write(wav_bytes(raw_pcm))
    with open("logs/diag_agc.wav", "wb") as f:
        f.write(wav_bytes(agc_pcm))

    def stat(name, ps):
        n50 = sum(1 for p in ps if p >= 0.5)
        print(f"{name}: 最高概率={max(ps):.2f} 均值={sum(ps)/len(ps):.2f} "
              f"≥0.5的块数={n50}/{len(ps)}", flush=True)

    print("\n=== 汇总 ===", flush=True)
    stat("VAD@原始音频", p_raw_all)
    stat("VAD@AGC音频 ", p_agc_all)
    print("原始RMS=%.4f AGC后RMS=%.4f" % (
        float(np.sqrt(np.mean((raw_pcm / 32768.0) ** 2))),
        float(np.sqrt(np.mean((agc_pcm / 32768.0) ** 2)))), flush=True)
    print("\n=== 云端转写（听验证）===", flush=True)
    try:
        print("原始路:", transcribe(wav_bytes(raw_pcm), cfg), flush=True)
    except Exception as e:
        print("原始路 ASR 失败:", e, flush=True)
    try:
        print("AGC路:", transcribe(wav_bytes(agc_pcm), cfg), flush=True)
    except Exception as e:
        print("AGC路 ASR 失败:", e, flush=True)
    print("\n=== 诊断结束 ===", flush=True)


if __name__ == "__main__":
    main()
