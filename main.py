# -*- coding: utf-8 -*-
"""小灵主程序：装配身体各部分 + 主事件循环。

启动:  python main.py           (或 start.bat)
停止:  Ctrl+C（会走关机仪式：大脑写总结→道别→退出）
"""
import datetime
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from body.config import load_config
from body.envboot import ensure_env
from body.events import EventBus, EventType
from body.logutil import get_logger

# 必须最先执行：独立启动时从 ~/.claude/settings.json 补齐 ANTHROPIC_* 变量
ensure_env()

log = get_logger("main")

TAG_SILENT = "【沉默】"
TAG_LOOK = "【看一眼】"


# ---------------- 工具 ----------------

def norm_text(t: str) -> str:
    """转写归一化：去空白标点，全角转半角。"""
    t = re.sub(r"[\s，。！？.,!?、：:；;~～]", "", t)
    return t


def wake_match(text: str, cfg) -> str:
    """唤醒词是否出现在前 N 字符内；命中返回去掉唤醒词前缀的剩余文本。"""
    n = norm_text(text)
    head = n[:cfg.wake_match_head_chars + 4]
    for w in cfg.wake_words:
        wn = norm_text(w)
        idx = head.find(wn)
        if idx != -1 and idx <= cfg.wake_match_head_chars:
            return n[idx + len(wn):]
    return None


def save_state(data: dict, cfg):
    try:
        with open(os.path.join(cfg.base_dir, "state", "session.json"), "w",
                  encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except OSError as e:
        log.warning("写 state 失败: %s", e)


def load_state(cfg) -> dict:
    p = os.path.join(cfg.base_dir, "state", "session.json")
    if os.path.exists(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            pass
    return {}


# ---------------- 主程序 ----------------

class MiniBot:
    def __init__(self):
        self.cfg = load_config()
        self._ensure_single_instance()
        self.bus = EventBus()
        self.brain = None
        self.ears = None
        self.mouth = None
        self.senses = None
        self.sched = None
        self.wakegate = None
        self.voiceprint = None
        # 会话状态机
        self.conv_session_id = None      # 大脑会话 id（对话窗口内 --resume 用）
        self.last_user_ts = 0.0          # 主人最后一次说话
        self.last_speak_ts = 0.0         # 小灵最后一次说话
        self.started_at = time.time()

    # ---------- 单实例 ----------

    def _ensure_single_instance(self):
        """防止双开：state/minibot.pid 里存着活实例的 pid 就退出。"""
        import psutil
        pid_file = os.path.join(self.cfg.base_dir, "state", "minibot.pid")
        if os.path.exists(pid_file):
            try:
                old = int(open(pid_file).read().strip())
                if psutil.pid_exists(old):
                    p = psutil.Process(old)
                    if "python" in p.name().lower() and p.is_running():
                        print(f"已有小灵实例在运行 (pid={old})，本次退出。")
                        log.warning("重复启动被单实例锁拦下 (pid=%s)", old)
                        sys.exit(0)
            except (ValueError, psutil.Error):
                pass
        os.makedirs(os.path.join(self.cfg.base_dir, "state"), exist_ok=True)
        with open(pid_file, "w") as f:
            f.write(str(os.getpid()))

    # ---------- 装配 ----------

    def setup(self):
        from body.brain import Brain
        from body.ears import Ears
        from body.memory import ensure_memory
        from body.mouth import Mouth
        from body.notify import Notifier
        from body.scheduler import Scheduler
        from body.senses import Senses

        ensure_memory()
        os.makedirs(os.path.join(self.cfg.base_dir, "state"), exist_ok=True)
        os.makedirs(os.path.join(self.cfg.base_dir, "snapshots"), exist_ok=True)

        self.brain = Brain(self.cfg)
        self.notifier = Notifier(self.cfg)
        self.mouth = Mouth(self.cfg)
        self.senses = Senses(self.cfg, on_event=self._on_sense_event)
        self.ears = Ears(self.cfg, self.bus)
        self.sched = Scheduler(self.cfg, self.bus, get_away=lambda: self.senses.user_away)
        if self.cfg.wakegate.enabled:
            from body.wakegate import WakeGate
            self.wakegate = WakeGate(self.cfg)
        if self.cfg.voiceprint.enabled:
            from body.voiceprint import Voiceprint
            self.voiceprint = Voiceprint(self.cfg)
            log.info("声纹锁%s", "已启用(有档案)" if self.voiceprint.has_profile()
                     else "待建档(放行中)")

    def start_threads(self):
        self.mouth.start()
        self.senses.start()
        self.ears.start()
        self.sched.start()
        self.bus.put(EventType.STARTUP, {})

    # ---------- 感官回调 ----------

    def _on_sense_event(self, kind: str, detail: str):
        log.info("系统事件: %s (%s)", kind, detail)
        self.bus.put(EventType.SYSTEM, {"kind": kind, "detail": detail})

    # ---------- 会话窗口 ----------

    def _in_conversation(self) -> bool:
        return (time.time() - self.last_user_ts
                < self.cfg.conversation.window_min * 60)

    def _exit_conversation_if_expired(self):
        if self.conv_session_id and not self._in_conversation():
            log.info("对话窗口超时，回到待唤醒")
            self.conv_session_id = None
            self.bus.exit_conversation()

    def _sync_session_from_disk(self):
        """文字终端(chat.py)是另一个进程：定期同步它写入的共享会话状态。
        只在对话窗口仍活跃时采纳会话id——过期的会话不再回吸，
        否则会和'窗口超时清理'每5秒乒乓一次（曾致日志刷屏）。"""
        from body import session as sess
        d = sess.load()
        ts = float(d.get("last_user_ts") or 0)
        if ts > self.last_user_ts:
            self.last_user_ts = ts
        sid = d.get("conv_session_id")
        if sid and sid != self.conv_session_id:
            if time.time() - ts < self.cfg.conversation.window_min * 60:
                self.conv_session_id = sid
                log.info("已同步文字终端的对话状态")

    # ---------- 大脑交互 ----------

    def _status(self) -> str:
        return self.senses.status_line()

    def _ask_brain(self, prompt: str, *, resume: bool, patrol: bool = False,
                   event_type: str = "", track_session: bool = False):
        """统一大脑调用 + 协议解析 + 说话。返回 BrainResult。
        track_session=True 时才更新对话会话 id（语音对话/看一眼）。"""
        from body import session as sess
        from body.brainlock import brain_lock
        sid = self.conv_session_id if (resume and self.conv_session_id) else None
        model = self.cfg.models.patrol if patrol else self.cfg.models.conversation
        tools = (self.cfg.brain.tools_patrol if patrol
                 else self.cfg.brain.tools_conversation)
        timeout = (self.cfg.brain.timeout_s if patrol
                   else self.cfg.brain.timeout_conversation_s)
        with brain_lock():
            r = self.brain.ask(prompt, resume_session=sid, model=model,
                               timeout_s=timeout, allowed_tools=tools)
        if not r.ok:
            # 失败：对话类道歉一次（夜间不说话），心跳静默
            log.warning("大脑失败: %s", r.error)
            from body.scheduler import is_night
            if event_type in ("WAKE_SPEECH", "CONV_SPEECH") and not is_night(self.cfg):
                self.mouth.say("哎呀，我脑子刚才卡了一下，再说一遍好不好。")
            return r
        if r.session_id and (track_session or resume):
            self.conv_session_id = r.session_id
            sess.save({"conv_session_id": r.session_id,
                       "last_user_ts": time.time()})
        self._handle_reply(r.result)
        return r

    def _handle_reply(self, text: str):
        """解析大脑回复首行协议标签。"""
        if not text:
            return
        first = text.splitlines()[0].strip()
        if first == TAG_SILENT:
            log.info("大脑保持沉默")
            return
        if first == TAG_LOOK:
            self._do_look()
            return
        m = re.match(r"^【通知[:：](?P<title>[^】]{0,60})】\s*$", first)
        if m:
            content = "\n".join(text.splitlines()[1:]).strip()
            self.notifier.push(f"小灵：{m.group('title')}", content)
            return
        # 普通回复 → 朗读
        self.last_speak_ts = time.time()
        self.mouth.say(text)

    def _do_look(self):
        """【看一眼】：拍照 → direct 模式喂图 / describe 模式转述 → 同会话追问。"""
        from body import eyes
        path = eyes.snapshot(self.cfg)
        if not path:
            self._ask_brain(
                "【视觉】刚才想拍照但摄像头没打开，跟主人说一下这个情况。",
                resume=True)
            return
        log.info("拍了照片 %s", path)
        if self.cfg.vision.mode == "direct":
            from body.prompts import look_followup
            self._ask_brain(
                look_followup(f"请用 Read 工具看这张照片: {path}"),
                resume=True, track_session=True)
        else:
            try:
                desc = eyes.describe(path, self.cfg)
            except Exception as e:
                log.warning("看图转述失败: %s", e)
                desc = "（这张图我没看清）"
            from body.prompts import look_followup
            self._ask_brain(look_followup(desc), resume=True)

    # ---------- 事件处理 ----------

    def _minutes_since_user(self) -> int:
        if not self.last_user_ts:
            return 999
        return int((time.time() - self.last_user_ts) / 60)

    def _process(self, ev):
        from body.prompts import heartbeat, night_journal, shutdown, speech, startup
        from body.scheduler import is_night

        t = ev.type
        if t == EventType.STARTUP:
            st = load_state(self.cfg)
            first = not st.get("ever_booted")
            save_state({**st, "ever_booted": True,
                        "booted_at": datetime.datetime.now().isoformat()}, self.cfg)
            self._ask_brain(startup(self._status(), first), resume=False,
                           patrol=True)

        elif t == EventType.AUDIO_SEGMENT:
            # ASR + 唤醒判定（主循环做，避免占着耳朵线程）
            # 非会话窗口：先过本地唤醒门卫（不出云、不花钱），像唤醒才送云端精转写
            from body.asr import transcribe
            wav = ev.payload["wav"]
            if self.mouth.busy():
                return  # 小灵正在说话：回声污染的段直接丢，别浪费声纹/转写
            self.senses.note_voice()
            if self._in_conversation():
                if not self._voice_ok(wav):
                    return  # 声纹锁：不是主人，丢弃（也省了云端转写）
                text = transcribe(wav, self.cfg)
                if not text:
                    return
                log.info("对话: %s", text)
                self.last_user_ts = time.time()
                self.bus.put(EventType.CONV_SPEECH, {"text": text})
            elif self.wakegate is not None and self.cfg.wakegate.enabled:
                local = self.wakegate.gate(wav)
                if local is None:
                    return  # 门卫拦下：无关语音，云端零消耗
                if not self._voice_ok(wav):
                    return  # 声纹锁：唤醒词对但不是主人的声音
                text = transcribe(wav, self.cfg) or local  # 云端精转写给大脑
                rest = wake_match(text, self.cfg)
                if rest is None:
                    rest = ""  # 本地说像唤醒但云端没匹配上——宁可放行（空串=只叫了名字）
                log.info("唤醒! 剩余: %s", rest)
                self.last_user_ts = time.time()
                self.bus.put(EventType.WAKE_SPEECH, {"text": rest})
            else:
                text = transcribe(wav, self.cfg)
                if not text:
                    return
                rest = wake_match(text, self.cfg)
                if rest is not None:
                    if not self._voice_ok(wav):
                        return
                    log.info("唤醒! 剩余: %s", rest)
                    self.last_user_ts = time.time()
                    self.bus.put(EventType.WAKE_SPEECH, {"text": rest})
                else:
                    log.debug("无关语音丢弃: %s", text)

        elif t == EventType.WAKE_SPEECH:
            self.last_user_ts = time.time()
            self._ask_brain(speech(ev.payload.get("text", ""), self._status(),
                                   is_wake=True), resume=False,
                           event_type="WAKE_SPEECH", track_session=True)

        elif t == EventType.CONV_SPEECH:
            self.last_user_ts = time.time()
            self._ask_brain(speech(ev.payload.get("text", ""), self._status(),
                                   is_wake=False), resume=True,
                           event_type="CONV_SPEECH", track_session=True)

        elif t == EventType.HEARTBEAT:
            self._ask_brain(heartbeat(self._status(), self._minutes_since_user()),
                            resume=False, patrol=True, event_type="HEARTBEAT")

        elif t == EventType.SYSTEM:
            kind = ev.payload.get("kind", "")
            detail = ev.payload.get("detail", "")
            if kind == "night_on":
                self.mouth.set_night(True)
                self._ask_brain(night_journal(), resume=False, patrol=True)
            elif kind == "night_off":
                self.mouth.set_night(False)
                self._ask_brain(
                    f"【系统】天亮了（{self._status()}）。夜间结束，"
                    "如果昨晚日志里有想对主人说的，现在简短说一句；没有就算了。",
                    resume=False, patrol=True)
            elif kind in ("net_off",):
                log.warning("断网中，跳过系统事件的大脑调用")
            else:
                self._ask_brain_from_prompts_system(detail, kind)

        elif t == EventType.REMINDER:
            text = ev.payload.get("text", "")
            from body.scheduler import is_night
            self.notifier.push(f"⏰ 小灵提醒：{text}", text)
            if not is_night(self.cfg) and not self.senses.user_away:
                self.mouth.say(f"主人，到点啦，提醒你：{text}")

        elif t == EventType.SHUTDOWN:
            self._ask_brain(shutdown(), resume=False, patrol=True)

    def _ask_brain_from_prompts_system(self, detail, kind):
        from body.prompts import system
        self._ask_brain(system(kind, detail), resume=False, patrol=True,
                        event_type="SYSTEM")

    # ---------- 关机仪式 ----------

    def _shutdown_ritual(self):
        log.info("关机仪式开始")
        self.bus.put(EventType.SHUTDOWN, {})
        ev = self.bus.get(timeout=2)
        if ev:
            try:
                self._process(ev)
            except Exception as e:
                log.error("关机仪式失败: %s", e)
        self.mouth.wait_idle(timeout=25)
        self.mouth.stop(drain=False)
        for part in (self.sched, self.senses, self.ears):
            try:
                part.stop()
            except Exception:
                pass

    # ---------- 主循环 ----------

    def _stop_requested(self) -> bool:
        """优雅停车：state/minibot_stop 文件存在 → 走关机仪式干净退出。
        （stop.bat 用这个；taskkill /F 强杀抓着麦克风的进程会搞死英特尔音频通路，
        2026-10-27 实测整个音频栈送全零、只能重启电脑救）"""
        p = os.path.join(self.cfg.base_dir, "state", "minibot_stop")
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass
            return True
        return False

    def run(self):
        self.setup()
        log.info("=== 小灵启动 ===")
        print("=== 小灵启动 ===  (Ctrl+C 休眠)")
        self.start_threads()
        try:
            while True:
                if self._stop_requested():
                    raise KeyboardInterrupt  # 复用优雅关机仪式
                ev = self.bus.get(timeout=5)
                self._sync_session_from_disk()
                self._exit_conversation_if_expired()
                self.mouth.set_night(self._night_now())
                if ev is None:
                    continue
                # 断网时挂起非关键事件（攒着，net_on 后大脑自然处理后续）
                # REMINDER 例外：推送失败没关系，嘴还能播报，不能丢
                if not self.senses.net_ok and ev.type in (
                        EventType.HEARTBEAT, EventType.SYSTEM):
                    continue
                try:
                    self._process(ev)
                except Exception as e:
                    log.error("处理 %s 失败: %s", ev.type.name, e, exc_info=True)
        except KeyboardInterrupt:
            print()
            self._shutdown_ritual()
            log.info("=== 小灵休眠 ===")
            print("=== 小灵休眠 ===")

    def _voice_ok(self, wav: bytes) -> bool:
        """声纹锁：未启用/未建档放行；不是主人的声音返回 False（不出云不进大脑）。"""
        if self.voiceprint is None or not self.cfg.voiceprint.enabled:
            return True
        ok, _ = self.voiceprint.verify(wav)
        return ok

    def _night_now(self) -> bool:
        from body.scheduler import is_night
        return is_night(self.cfg) and self.cfg.night.mute_speech


if __name__ == "__main__":
    MiniBot().run()
