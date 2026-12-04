# -*- coding: utf-8 -*-
"""声纹建档：录主人 5 句话建立声纹档案（state/voiceprint.npz）。
小灵会用语音引导，跟着说即可。运行前请先停掉守护进程（stop.bat）。
"""
import io
import json
import os
import queue
import sys
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import sounddevice as sd

from body.config import load_config
from body.ears import resolve_input_device
from body.logutil import get_logger
from body.mouth import Mouth
from body.vad import SileroVAD
from body.voiceprint import Voiceprint

log = get_logger("enroll")

NEED = 8          # 需要的有效样本数（多条件建档，覆盖音量/距离变化）
MIN_S = 2.5       # 每句最短秒数
TIMEOUT_S = 90    # 每句等待上限


def stop_file_path(cfg) -> str:
    return os.path.join(cfg.base_dir, "state", "enroll_stop")


def stop_requested(cfg) -> bool:
    """优雅停车：touch state/enroll_stop 文件 → 脚本说完当前句干净退出。
    （教训：taskkill /F 强杀抓着麦克风的进程会把英特尔音频通路搞死，只能重启救）"""
    p = stop_file_path(cfg)
    if os.path.exists(p):
        try:
            os.remove(p)
        except OSError:
            pass
        return True
    return False

# 刻意变换条件：正常/大声/小声/快说/远距——档案覆盖主人真实使用变化
# （教训：5句同姿势建档，之后换个坐姿相似度就从0.76掉到0.11）
PROMPTS = [
    "开始重新建声纹档案，一共八句，请按提示变换说话方式。第一句，正常音量，随便说说你今天做了什么。",
    "第二句，还是正常音量，说说你喜欢吃什么。",
    "第三句，请大声一点，介绍一个你的爱好。",
    "第四句，请小声一点，像平时悄悄话那样，聊聊最近的天气。",
    "第五句，语速自然随意地，随便说点什么。",
    "第六句，随便念几个数字，比如幸运数字加年份。",
    "第七句，请离电脑稍微远一点，正常音量，说说你明天打算做什么。",
    "最后一句，回到电脑前正常位置，随便说点什么，越长越好。",
]


def to_wav(pcm: np.ndarray) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(pcm.tobytes())
    return b.getvalue()


def capture(q, vad, cfg, timeout_s=TIMEOUT_S, raw_peak=None, run_peak=None):
    """录一段完整的说话（VAD 起止），返回 (wav, 时长s)；超时返回 (None, 0)，
    优雅停车返回 (None, -1)。"""
    t0 = time.time()
    t_diag = t0
    pre, buf = [], []
    in_speech = False
    silence_ms = speech_ms = 0
    while time.time() - t0 < timeout_s:
        if stop_requested(cfg):
            return None, -1
        try:
            blk = q.get(timeout=0.5)
        except queue.Empty:
            blk = None
        now = time.time()
        if raw_peak is not None and now - t_diag > 5:  # 每5秒电平诊断
            gain = min(max(0.30 / max(run_peak[0], 1e-4), 1.0), 16.0)
            log.info("等待说话… 近5s原始峰值=%.4f 当前增益=%.1f倍", raw_peak[0], gain)
            raw_peak[0] = 0.0
            t_diag = now
        if blk is None:
            continue
        p = vad.prob(blk)
        if not in_speech:
            pre.append(blk)
            if len(pre) > 12:
                pre.pop(0)
            if p >= 0.5:
                in_speech = True
                buf = list(pre) + [blk]
        else:
            buf.append(blk)
            if p >= 0.35:
                silence_ms = 0
            else:
                silence_ms += 32
                if silence_ms >= 700 or (len(buf) * 32) >= 15000:
                    pcm = np.concatenate(buf)
                    vad.reset()
                    return to_wav(pcm), len(pcm) / 16000
    return None, 0


def main():
    cfg = load_config()
    mouth = Mouth(cfg)
    mouth.start()
    vp = Voiceprint(cfg)
    vad = SileroVAD(os.path.join(cfg.base_dir, cfg.vad.model_path), 16000, 512)
    q: "queue.Queue[np.ndarray]" = queue.Queue()
    run_peak = [0.01]   # AGC 近期峰值追踪（与耳朵一致，目标峰值≈0.3）
    raw_peak = [0.0]    # 增益前原始峰值（诊断用）

    def cb(indata, frames, t, status):
        # 软件 AGC：与耳朵(ears.py)相同。注意必须用「麦克风阵列 2」——
        # 实测阵列3回调不触发、默认端点死寂（见 config.yaml 注释）
        f = indata[:, 0].astype(np.float32) / 32768.0
        peak = float(np.max(np.abs(f)))
        raw_peak[0] = max(raw_peak[0], peak)
        run_peak[0] = 0.97 * run_peak[0] + 0.03 * max(peak, 0.005)
        gain = min(max(0.30 / max(run_peak[0], 1e-4), 1.0), 16.0)
        blk = (f * gain * 32768.0).clip(-32768, 32767).astype(np.int16)
        q.put(blk)

    status_path = os.path.join(cfg.base_dir, "state", "enroll_status.json")

    def status(**kw):
        with open(status_path, "w", encoding="utf-8") as f:
            json.dump(kw, f, ensure_ascii=True)

    status(phase="start", collected=0, need=NEED)
    wavs = []
    dev = resolve_input_device(cfg)
    log.info("建档使用输入设备: %s",
             sd.query_devices(dev)["name"] if dev is not None else "默认")
    with sd.InputStream(samplerate=16000, channels=1, dtype="int16",
                        blocksize=512, device=dev, callback=cb):
        for i, prompt in enumerate(PROMPTS):
            mouth.say(prompt)
            mouth.wait_idle(30)
            status(phase=f"listening {i+1}/{NEED}", collected=len(wavs), need=NEED)
            while True:  # 太短就重来这句
                wav, dur = capture(q, vad, cfg, raw_peak=raw_peak,
                                   run_peak=run_peak)
                if dur < 0:  # 优雅停车
                    mouth.say("好的，先到这里，档案还没存，随时叫我继续。")
                    status(phase="stopped", collected=len(wavs), need=NEED)
                    mouth.wait_idle(15)
                    return
                if wav is None:
                    log.error("第%d句等待超时", i + 1)
                    mouth.say("等太久了，建档中断，重新运行我再试一次。")
                    status(phase="timeout", collected=len(wavs), need=NEED)
                    mouth.wait_idle(20); mouth.stop(drain=False)
                    return
                if dur >= MIN_S:
                    log.info("第%d句 %.1fs OK", i + 1, dur)
                    wavs.append(wav)
                    break
                log.info("第%d句太短(%.1fs)，重录", i + 1, dur)

    embs = [vp.embed(w) for w in wavs]
    embs = [e for e in embs if e is not None]
    if len(embs) < 3:
        mouth.say("样本太少，建档失败，再试一次吧。")
        status(phase="failed", collected=len(embs), need=NEED)
        mouth.wait_idle(20); mouth.stop(drain=False)
        return
    # 自动剔毒：与其他句平均相似度<0.3 的是"变声线"毒样本
    # （2026-10-27 实测：8句里混进2句与其他句仅0.06~0.3相关的，会拉垮档案）
    while len(embs) > 3:
        m = len(embs)
        means = [float(np.mean([np.dot(embs[i], embs[j])
                                for j in range(m) if j != i]))
                 for i in range(m)]
        worst = int(np.argmin(means))
        if means[worst] >= 0.3:
            break
        log.warning("剔除离群样本(与其他句平均%.2f)", means[worst])
        embs.pop(worst)
    # 样本间两两相似度（自检一致性）
    n = len(embs)
    sims = [float(np.dot(embs[i], embs[j]))
            for i in range(n) for j in range(i + 1, n)]
    log.info("样本间相似度: min=%.3f mean=%.3f", min(sims), sum(sims) / len(sims))
    vp.save_profile(embs)
    mouth.say("建档完成。从现在起，我只认你的声音啦。")
    mouth.wait_idle(25)
    mouth.stop(drain=False)
    status(phase="done", collected=n, need=NEED,
           self_sim_min=round(min(sims), 3))
    log.info("建档完成 %d 条", n)


if __name__ == "__main__":
    main()
