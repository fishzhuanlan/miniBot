# -*- coding: utf-8 -*-
"""小灵的文字终端：不方便说话时给它们发文字。

用法:
  chat.bat                       交互式（回车发送，Ctrl+C/输入"退出"结束）
  chat.bat --voice               回复同时朗读出来（默认静默只显文字）
  python chat.py "下午三点提醒我开会"   单条快速发送
特点: 与语音通道共享同一段对话记忆（10分钟窗口内互通上下文）。
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from body import session as sess
from body.brain import Brain
from body.brainlock import brain_lock
from body.config import load_config
from body.envboot import ensure_env
from body.logutil import get_logger
from body.notify import Notifier

ensure_env()
log = get_logger("chat")

TAG_SILENT = "【沉默】"
TAG_LOOK = "【看一眼】"


class Chat:
    def __init__(self, voice: bool = False):
        self.cfg = load_config()
        self.brain = Brain(self.cfg)
        self.notifier = Notifier(self.cfg)
        self.voice = voice
        self.mouth = None

    # ---------- 声音（默认关；夜间强制关） ----------

    def _speak(self, text: str):
        if not self.voice:
            return
        from body.scheduler import is_night
        if is_night(self.cfg):
            print("  （夜间模式，不朗读）")
            return
        if self.mouth is None:
            from body.mouth import Mouth
            self.mouth = Mouth(self.cfg)
            self.mouth.start()
        self.mouth.say(text)

    # ---------- 发送 ----------

    def send(self, text: str) -> str:
        now = time.strftime("%Y-%m-%d %H:%M")
        first = not sess.in_window(self.cfg.conversation.window_min)
        tag = "唤醒" if first else "对话"
        prompt = (f"【文字·{tag}】主人通过文字终端说：{text}\n"
                  f"（现在 {now}。主人在打字不便说话，你照常回复即可；"
                  "回复要读给主人听或看，保持简短口语化；需要看东西就回【看一眼】。）")
        resume = sess.get_conv_session() if not first else None
        with brain_lock():
            r = self.brain.ask(prompt, resume_session=resume,
                               model=self.cfg.models.conversation,
                               timeout_s=self.cfg.brain.timeout_conversation_s,
                               allowed_tools=self.cfg.brain.tools_conversation)
        if not r.ok:
            return f"（大脑没响应：{r.error}）"
        sess.save({"conv_session_id": r.session_id or sess.get_conv_session(),
                   "last_user_ts": time.time()})
        reply = (r.result or "").strip()
        if reply.splitlines()[0].strip() == TAG_LOOK:
            print("  [小灵看了一眼摄像头……]")
            reply = self._look_followup()
        if reply.splitlines()[0].strip() == TAG_SILENT:
            return "（沉默）"
        m = re.match(r"^【通知[:：](?P<title>[^】]{0,60})】\s*$",
                     reply.splitlines()[0].strip())
        if m:
            content = "\n".join(reply.splitlines()[1:]).strip()
            ok = self.notifier.push(f"小灵：{m.group('title')}", content)
            return "（已推送到你微信）" if ok else "（推送失败/未配置token）"
        self._speak(reply)
        return reply

    def _look_followup(self) -> str:
        from body import eyes
        path = eyes.snapshot(self.cfg)
        sid = sess.get_conv_session()
        kw = dict(resume_session=sid,
                  timeout_s=self.cfg.brain.timeout_conversation_s,
                  allowed_tools=self.cfg.brain.tools_conversation)
        if not path:
            r = self.brain.ask("【视觉】摄像头没打开，跟主人说一下。", **kw)
            return (r.result or "").strip()
        if self.cfg.vision.mode == "direct":
            r = self.brain.ask(f"【视觉】请用 Read 工具看这张照片: {path}，看完正常回复主人。",
                               **kw)
            reply = (r.result or "").strip()
        else:
            desc = eyes.describe(path, self.cfg)
            r = self.brain.ask(f"【视觉】照片内容：{desc}\n正常回复主人。",
                               **kw)
            reply = (r.result or "").strip()
        self._speak(reply)
        return reply

    def close(self):
        if self.mouth:
            self.mouth.wait_idle(30)
            self.mouth.stop(drain=False)


def main():
    args = sys.argv[1:]
    voice = "--voice" in args
    args = [a for a in args if a != "--voice"]
    chat = Chat(voice=voice)

    if args:  # 单条模式
        print(chat.send(" ".join(args)))
        chat.close()
        return

    mode = "回复会朗读" if voice else "静默模式（--voice 可开朗读）"
    print(f"=== 小灵文字终端 === {mode}（输入 退出 或 Ctrl+C 结束）")
    try:
        while True:
            try:
                text = input("你> ").strip()
            except EOFError:
                break
            if not text:
                continue
            if text in ("exit", "quit", "退出"):
                break
            t0 = time.time()
            print(f"小灵> {chat.send(text)}   [{time.time()-t0:.0f}s]")
    except KeyboardInterrupt:
        pass
    print("（文字终端关闭）")
    chat.close()


if __name__ == "__main__":
    main()
