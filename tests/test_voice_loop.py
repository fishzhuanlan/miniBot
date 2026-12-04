# -*- coding: utf-8 -*-
"""代主人说话：合成一句话从喇叭播出，让真实守护进程的耳朵听到。
用法: python tests/test_voice_loop.py [要说的话]
"""
import asyncio
import sys

import miniaudio
import numpy as np
import sounddevice as sd
import edge_tts

VOICE = "zh-CN-XiaoxiaoNeural"


async def synth(text: str) -> bytes:
    com = edge_tts.Communicate(text, VOICE, rate="+12%")
    buf = bytearray()
    async for c in com.stream():
        if c["type"] == "audio":
            buf.extend(c["data"])
    return bytes(buf)


def main():
    text = sys.argv[1] if len(sys.argv) > 1 else "小灵你好，今天过得怎么样呀？"
    print(f"[voice] 合成: {text}")
    mp3 = asyncio.run(synth(text))
    d = miniaudio.decode(mp3, nchannels=1, sample_rate=24000,
                         output_format=miniaudio.SampleFormat.SIGNED16)
    pcm = np.frombuffer(d.samples, dtype=np.int16)
    pcm = (pcm.astype(np.float32) * 1.0).clip(-32768, 32767).astype(np.int16)
    print(f"[voice] 从喇叭播出 {len(pcm)/d.sample_rate:.1f}s ……")
    sd.play(pcm, d.sample_rate)
    sd.wait()
    print("[voice] 播放完毕，等待小灵的耳朵和大脑反应……")


if __name__ == "__main__":
    main()
