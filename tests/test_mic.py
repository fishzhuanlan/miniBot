# -*- coding: utf-8 -*-
"""A2 硬件测试：录 3 秒，打印 RMS 电平，然后回放。"""
import sys, time, wave, tempfile, os
import numpy as np
import sounddevice as sd

SR = 16000
DUR = 3

def main():
    print("[test_mic] 默认输入设备:", sd.query_devices(kind="input")["name"])
    print(f"[test_mic] 开始录音 {DUR} 秒，请说话……")
    rec = sd.rec(int(SR * DUR), samplerate=SR, channels=1, dtype="int16")
    sd.wait()
    audio = rec.flatten()
    rms = float(np.sqrt(np.mean((audio.astype(np.float32) / 32768.0) ** 2)))
    peak = float(np.max(np.abs(audio)) / 32768.0)
    print(f"[test_mic] RMS={rms:.4f}  peak={peak:.4f}  (说话时 RMS 应 > 0.01)")
    print("[test_mic] 回放中……")
    sd.play(audio, SR)
    sd.wait()
    print("[test_mic] OK" if rms > 0.005 else "[test_mic] WARN: 电平偏低，请检查麦克风选择")

if __name__ == "__main__":
    main()
