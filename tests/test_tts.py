# -*- coding: utf-8 -*-
"""A3 硬件测试：edge-tts 合成中文 → miniaudio 解码 → sounddevice 播放（无 ffmpeg 依赖）。"""
import asyncio
import numpy as np
import sounddevice as sd
import edge_tts
import miniaudio

TEXT = "你好主人，我是小灵，我现在住在你的笔记本电脑里，很高兴认识你。"
VOICE = "zh-CN-XiaoxiaoNeural"
RATE = "+12%"

def synth_sync(text: str) -> bytes:
    async def _run():
        com = edge_tts.Communicate(text, VOICE, rate=RATE)
        buf = bytearray()
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)
    return asyncio.run(_run())

def main():
    print(f"[test_tts] 合成: {TEXT}")
    mp3 = synth_sync(TEXT)
    print(f"[test_tts] mp3 {len(mp3)} bytes, 解码播放……")
    decoded = miniaudio.decode(mp3)  # mp3 → PCM (默认 24k/mono? 按源)
    pcm = np.frombuffer(decoded.samples, dtype=np.int16)
    sd.play(pcm, decoded.sample_rate)
    sd.wait()
    print("[test_tts] OK")

if __name__ == "__main__":
    main()
