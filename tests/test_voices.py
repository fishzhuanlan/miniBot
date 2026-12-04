# -*- coding: utf-8 -*-
"""音色盲听对比：修复解码后，同一段话用不同音色播出。听完后告诉 Claude 几号好听。"""
import asyncio
import sys

import miniaudio
import numpy as np
import sounddevice as sd
import edge_tts

CANDIDATES = [
    ("1号，晓伊，活泼", "zh-CN-XiaoyiNeural", "+12%", "+0Hz"),
    ("2号，晓晓，升高音调", "zh-CN-XiaoxiaoNeural", "+12%", "+15Hz"),
    ("3号，晓伊，升高音调", "zh-CN-XiaoyiNeural", "+12%", "+10Hz"),
]
SENTENCE = "你好呀主人，我是小灵，今天过得怎么样？记得多喝水哦。"


async def synth(text, voice, rate, pitch) -> bytes:
    com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    buf = bytearray()
    async for c in com.stream():
        if c["type"] == "audio":
            buf.extend(c["data"])
    return bytes(buf)


def play(mp3: bytes):
    d = miniaudio.decode(mp3, nchannels=1,
                         output_format=miniaudio.SampleFormat.SIGNED16)
    sd.play(np.frombuffer(d.samples, dtype=np.int16), d.sample_rate)
    sd.wait()


async def main():
    for announce, voice, rate, pitch in CANDIDATES:
        print(f"播放 {announce} ……")
        play(await asyncio.run(synth(announce.replace("，", "，"), voice, rate, pitch)))
        await asyncio.sleep(0.4)
        play(await asyncio.run(synth(SENTENCE, voice, rate, pitch)))
        await asyncio.sleep(1.2)
    print("三段播完。")


if __name__ == "__main__":
    asyncio.run(main())
