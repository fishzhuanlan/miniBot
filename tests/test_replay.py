# -*- coding: utf-8 -*-
"""语音回放测试：把合成语音(wav bytes)喂给真实的 AUDIO_SEGMENT 处理链。
覆盖: 本地唤醒门卫 → 云端ASR → 唤醒判定 → 大脑 → 嘴巴说话 → 会话窗口内追问。
用法: python tests/test_replay.py
"""
import asyncio
import io
import os
import sys
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import miniaudio
import numpy as np
import edge_tts


def tts_wav(text: str) -> bytes:
    """合成一句话 → 16k/16bit/mono wav bytes（与耳朵产出的格式完全一致）"""
    async def run():
        com = edge_tts.Communicate(text, "zh-CN-XiaoxiaoNeural", rate="+12%")
        buf = bytearray()
        async for c in com.stream():
            if c["type"] == "audio":
                buf.extend(c["data"])
        return bytes(buf)
    mp3 = asyncio.run(run())
    d = miniaudio.decode(mp3, nchannels=1, sample_rate=16000,
                         output_format=miniaudio.SampleFormat.SIGNED16)
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(d.samples)
    return b.getvalue()


def main():
    from body.events import Event, EventType
    from main import MiniBot

    bot = MiniBot()          # 单实例锁：需先停掉守护进程
    bot.setup()
    bot.mouth.start()
    bot.senses.start()

    def feed_wav(wav: bytes, label: str):
        print(f"\n>>> {label}")
        t0 = time.time()
        bot._process(Event(EventType.AUDIO_SEGMENT, {"wav": wav}, seq=int(time.time() * 1000)))
        # AUDIO_SEGMENT 处理只会把 WAKE/CONV_SPEECH 放进 bus，手动消费它
        ev = bot.bus.get(timeout=5)
        if ev is None:
            print(f"    （{time.time()-t0:.1f}s）无事件产生——语音被丢弃")
            return
        print(f"    产生事件 {ev.type.name} payload={ev.payload.get('text','')!r}")
        bot._process(ev)     # → 大脑 → 嘴巴
        print(f"    完成 {time.time()-t0:.1f}s")

    # 1) 唤醒句
    feed_wav(tts_wav("小灵你好，今天过得怎么样呀"), "模拟主人说「小灵你好，今天过得怎么样呀」")
    # 2) 会话窗口内追问（应免唤醒直接回答）
    feed_wav(tts_wav("我感觉有点累，你说我该休息一下吗"), "模拟主人追问（免唤醒）")
    # 3) 无关语音（应被门卫拦截，云端零消耗）
    feed_wav(tts_wav("hello everyone, let's start the meeting"), "模拟无关英语语音（门卫应拦下）")

    bot.mouth.wait_idle(40)
    bot.mouth.stop(drain=False)
    os.remove(os.path.join(bot.cfg.base_dir, "state", "minibot.pid"))
    print("\n回放测试完成")


if __name__ == "__main__":
    main()
