# -*- coding: utf-8 -*-
"""唤醒门卫调参：合成几条唤醒语音，对比 whisper tiny 不同解码参数的识别效果。"""
import asyncio
import io
import os
import sys
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
from pypinyin import lazy_pinyin

from body.config import load_config
from body.wakegate import WakeGate

PHRASES = ["小灵小灵", "小灵，今天天气怎么样？", "小灵，你在吗？", "帮我看看这个"]


def pinyin_match(text, patterns):
    py = "".join(lazy_pinyin(text)).lower()
    return any(p in py[:12] for p in patterns), py


async def synth_all():
    import edge_tts
    wavs = {}
    for v in ("zh-CN-XiaoyiNeural", "zh-CN-YunxiNeural"):
        for p in PHRASES:
            c = edge_tts.Communicate(p, v)
            mp3 = b"".join([d["data"] async for d in c.stream() if d["type"] == "audio"])
            import miniaudio
            dec = miniaudio.decode(mp3, nchannels=1,
                                   output_format=miniaudio.SampleFormat.SIGNED16,
                                   sample_rate=16000)
            b = io.BytesIO()
            with wave.open(b, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes(np.frombuffer(dec.samples, dtype=np.int16).tobytes())
            wavs[(v.split("-")[2][:6], p)] = b.getvalue()
    return wavs


def run_variant(model, wavs, patterns, tag, **kw):
    ok = tot = 0
    fails = []
    for (v, phrase), wav in wavs.items():
        pcm = np.frombuffer(
            wave.open(io.BytesIO(wav), "rb").readframes(10**9), dtype=np.int16)
        audio = pcm.astype(np.float32) / 32768.0
        segs, _ = model.transcribe(audio, **kw)
        text = "".join(s.text for s in segs).strip()
        m, py = pinyin_match(text, patterns)
        tot += 1
        should = "小灵" in phrase
        if m == should:
            ok += 1
        else:
            fails.append(f"    {v}「{phrase}」→ 识别「{text}」拼音[{py[:16]}] {'漏放' if m and not should else '误拦' if should else ''}")
    print(f"{tag}: {ok}/{tot} 正确", flush=True)
    for f in fails:
        print(f, flush=True)


def main():
    cfg = load_config()
    wavs = asyncio.run(synth_all())
    print(f"合成 {len(wavs)} 条测试语音（2音色×4句）\n", flush=True)

    from faster_whisper import WhisperModel
    model = WhisperModel(os.path.join(cfg.base_dir, cfg.wakegate.model_path),
                         device="cpu", compute_type="int8")
    pats = ["".join(lazy_pinyin(p)).lower() for p in ["小灵", "小玲", "小林"]]

    run_variant(model, wavs, pats, "A 现行(zh,beam1)",
                language="zh", beam_size=1)
    run_variant(model, wavs, pats, "B +无前文条件",
                language="zh", beam_size=1, condition_on_previous_text=False)
    run_variant(model, wavs, pats, "C +小灵提示词",
                language="zh", beam_size=1, condition_on_previous_text=False,
                initial_prompt="名字叫小灵，唤醒词是小灵。")
    run_variant(model, wavs, pats, "D beam5+提示",
                language="zh", beam_size=5, condition_on_previous_text=False,
                initial_prompt="名字叫小灵，唤醒词是小灵。")


if __name__ == "__main__":
    main()
