# -*- coding: utf-8 -*-
"""A/B 对照：同一个设备（麦克风阵列 3）四种打开方式，看哪种能收到数据。
运行期间请持续说话。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import sounddevice as sd

DEV_NAME = "麦克风阵列 3"


def find_dev():
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0 and DEV_NAME in d["name"]:
            return i
    return None


def stats(x):
    f = x.astype(np.float32) / 32768.0
    return f"块数={len(x)} RMS={np.sqrt(np.mean(f**2)):.4f} 峰值={np.max(np.abs(f)):.4f}"


dev = find_dev()
print(f"设备[{dev}] {sd.query_devices(dev)['name']}", flush=True)

# A. 阻塞式 sd.rec（探测时验证过能听到）
rec = sd.rec(int(3 * 16000), samplerate=16000, channels=1, dtype="int16", device=dev)
sd.wait()
print("A 阻塞式rec        :", stats(rec[:, 0]), flush=True)

# B. 回调 + blocksize=512（enroll/ears 目前的用法）
got = []
with sd.InputStream(samplerate=16000, channels=1, dtype="int16",
                    blocksize=512, device=dev,
                    callback=lambda id_, fr, t, s: got.append(np.copy(id_[:, 0]))):
    time.sleep(3)
print(f"B 回调+512块       : ", stats(np.concatenate(got)) if got else "回调一次都没触发!!", flush=True)

# C. 回调 + 默认块长
got = []
with sd.InputStream(samplerate=16000, channels=1, dtype="int16",
                    device=dev,
                    callback=lambda id_, fr, t, s: got.append(np.copy(id_[:, 0]))):
    time.sleep(3)
print(f"C 回调+默认块      : ", stats(np.concatenate(got)) if got else "回调一次都没触发!!", flush=True)

# D. 4通道回调（该设备原生 4ch@16k），取第 0 通道
got = []
with sd.InputStream(samplerate=16000, channels=4, dtype="int16",
                    blocksize=512, device=dev,
                    callback=lambda id_, fr, t, s: got.append(np.copy(id_[:, 0]))):
    time.sleep(3)
if got:
    allch = np.concatenate(got)
    print(f"D 回调4ch取ch0     : 块数={len(got)} " +
          " ".join(f"ch{c}峰值={np.max(np.abs(allch[:, c]))/32768:.4f}" for c in range(4)), flush=True)
else:
    print("D 回调4ch          : 回调一次都没触发!!", flush=True)
print("=== 结束 ===", flush=True)
