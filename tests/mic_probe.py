# -*- coding: utf-8 -*-
"""逐个探测所有输入设备：每个录 3.5 秒，报告 RMS/峰值，找出还活着的麦克风。
运行期间请持续说话。"""
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import sounddevice as sd

CANDS = [None, 0, 1, 18, 19, 20, 21, 4, 5, 9, 11]  # None=默认
DUR = 3.5

print("=== 探测开始，请持续说话 ===", flush=True)
for dev in CANDS:
    name = "默认" if dev is None else str(dev)
    try:
        rec = sd.rec(int(DUR * 16000), samplerate=16000, channels=1,
                     dtype="int16", device=dev)
        sd.wait()
        f = rec[:, 0].astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(f ** 2)))
        peak = float(np.max(np.abs(f)))
        dead = "  <-- 死" if peak < 0.005 else ("  <-- 有声音!" if peak > 0.02 else "")
        try:
            dn = "默认设备" if dev is None else sd.query_devices(dev)["name"]
        except Exception:
            dn = "?"
        print(f"[{name}] {dn[:36]:38s} RMS={rms:.4f} 峰值={peak:.4f}{dead}", flush=True)
    except Exception as e:
        print(f"[{name}] 打不开: {str(e)[:80]}", flush=True)
print("=== 探测结束 ===", flush=True)
