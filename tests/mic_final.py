# -*- coding: utf-8 -*-
"""最后的候选：WASAPI[9]@48k 和 Realtek[18]@44.1k，回调+内容一起验。
小灵语音发令，用户说话 8 秒/设备。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import sounddevice as sd

from body.config import load_config
from body.logutil import get_logger
from body.mouth import Mouth

log = get_logger("micfinal")


def resample(x, sr_from, sr_to=16000):
    """线性插值重采样到 16k（语音够用）。"""
    n = int(len(x) * sr_to / sr_from)
    t_new = np.linspace(0, len(x) - 1, n)
    return np.interp(t_new, np.arange(len(x)), x).astype(np.int16)


def test_dev(dev, rate, mouth, label):
    got = []
    try:
        with sd.InputStream(samplerate=rate, channels=1, dtype="int16",
                            blocksize=int(rate * 0.032), device=dev,
                            callback=lambda d, f, t, s: got.append(np.copy(d[:, 0]))):
            mouth.say(label)
            mouth.wait_idle(20)
            time.sleep(8)
    except Exception as e:
        print(f"[{dev}@{rate}] 打不开: {str(e)[:70]}", flush=True)
        return
    if not got:
        print(f"[{dev}@{rate}] 回调0次!!", flush=True)
        return
    x = np.concatenate(got)
    x16 = resample(x.astype(np.float32) / 32768.0, rate) * 32768
    f = np.abs(x16) / 32768.0
    print(f"[{dev}@{rate}] 回调OK 块数={len(got)} 16k后RMS={np.sqrt(np.mean(f**2)):.5f} "
          f"峰值={np.max(f):.5f} {'<== 有声音!!' if np.max(f) > 0.03 else '(静)'}",
          flush=True)


def main():
    cfg = load_config()
    mouth = Mouth(cfg)
    mouth.start()
    time.sleep(1)
    mouth.say("最后的测试，共两轮，每轮听到提示后请连续说八秒话。")
    mouth.wait_idle(20)
    test_dev(9, 48000, mouth, "第一轮，请开始说话。")
    time.sleep(1)
    test_dev(18, 44100, mouth, "第二轮，请开始说话。")
    mouth.say("测试完成，谢谢。")
    mouth.wait_idle(15)
    mouth.stop(drain=False)
    print("=== 结束 ===", flush=True)


if __name__ == "__main__":
    main()
