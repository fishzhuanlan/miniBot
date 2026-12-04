# -*- coding: utf-8 -*-
"""Phase D 合成对话测试：跳过麦克风，直接注入事件驱动主循环。
验证：唤醒对话 → 【看一眼】闭环 → 会话 resume。全程真实大脑+真实喇叭。
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from body.events import Event, EventBus, EventType
from body.logutil import get_logger

log = get_logger("synth")


def main():
    from main import MiniBot
    bot = MiniBot()
    bot.setup()
    bot.mouth.start()          # 只要嘴巴线程（耳朵/心跳不启动）
    bus = EventBus()

    def ask(ev_type, payload):
        ev = Event(ev_type, payload, seq=int(time.time() * 1000))
        t0 = time.time()
        bot._process(ev)
        log.info("== %s 处理耗时 %.1fs ==", ev_type.name, time.time() - t0)

    print("\n[1] 唤醒对话：模拟主人说「小灵，用一句话介绍你自己」……")
    ask(EventType.WAKE_SPEECH, {"text": "用一句话介绍你自己"})

    print("\n[2] 连续对话（应 resume 上一会话）：「你看看我桌上有什么东西」……")
    ask(EventType.CONV_SPEECH, {"text": "你看看我桌上有什么东西"})

    print("\n[3] 心跳（巡逻模型，预期沉默）：")
    ask(EventType.HEARTBEAT, {})

    print("\n[4] 关机仪式（大脑写总结+道别）：")
    ask(EventType.SHUTDOWN, {})

    bot.mouth.wait_idle(timeout=30)
    bot.mouth.stop(drain=False)
    print("\n合成测试完成。")


if __name__ == "__main__":
    main()
