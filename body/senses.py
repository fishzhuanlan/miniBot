# -*- coding: utf-8 -*-
"""系统感官：电池 / 网络通断 / 键鼠闲置（主人是否在电脑前）。

30 秒轮询，只上报"变化沿"，并维护一份可查询的系统状态快照。
"""
import ctypes
import threading
import time
from typing import Callable, Dict, Optional

import requests

from .config import Config
from .logutil import get_logger

log = get_logger("senses")


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def idle_seconds() -> float:
    """距上次键鼠输入的秒数（Windows GetLastInputInfo）。"""
    info = _LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
    if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        millis = ctypes.windll.kernel32.GetTickCount() - info.dwTime
        return max(0.0, millis / 1000.0)
    return 0.0


class Senses:
    """轮询线程 + 状态查询 + 变化沿回调。

    on_event(kind: str, detail: str) 回调种类：
      battery_low / plugged / unplugged / net_off / net_on / user_away / user_back
    """

    def __init__(self, cfg: Config, on_event: Callable[[str, str], None]):
        self.cfg = cfg
        self._on_event = on_event
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        # 状态快照（主循环组 prompt 用）
        self.battery_pct: Optional[int] = None
        self.plugged: Optional[bool] = None
        self.net_ok: bool = True
        self.user_away: bool = False
        self._net_off_since: Optional[float] = None
        self._battery_low_fired = False
        self._last_voice_ts: Optional[float] = None  # 主循环喂进来

    # ---------- 生命周期 ----------

    def start(self):
        self._thread = threading.Thread(target=self._run, name="senses", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def note_voice(self):
        """主循环每次收到人声时调用——说话=主人在。"""
        self._last_voice_ts = time.time()

    def status_line(self) -> str:
        """给 prompt 用的系统状态一行字。"""
        bat = "电量未知"
        if self.battery_pct is not None:
            bat = f"电量{self.battery_pct}%"
            if self.plugged is True:
                bat += "(充电中)"
            elif self.plugged is False:
                bat += "(用电池)"
        net = "网络正常" if self.net_ok else "网络断了"
        pres = "主人不在电脑前" if self.user_away else "主人在电脑旁"
        return f"{bat}，{net}，{pres}"

    # ---------- 轮询 ----------

    def _run(self):
        while not self._stop.is_set():
            try:
                self._poll_once()
            except Exception as e:
                log.error("感官轮询异常: %s", e)
            self._stop.wait(self.cfg.senses.poll_interval_s)

    def _poll_once(self):
        self._poll_battery()
        self._poll_network()
        self._poll_presence()

    def _poll_battery(self):
        import psutil
        b = psutil.sensors_battery()
        if b is None:
            return
        self.battery_pct = int(b.percent)
        plugged_now = bool(b.power_plugged)
        if self.plugged is not None and plugged_now != self.plugged:
            if plugged_now:
                self._on_event("plugged", "主人插上了电源")
                self._battery_low_fired = False  # 复位
            else:
                self._on_event("unplugged", "电源被拔掉了，改用电池")
        self.plugged = plugged_now
        if (not plugged_now and self.battery_pct <= 20
                and not self._battery_low_fired):
            self._battery_low_fired = True
            self._on_event("battery_low", f"电池只剩{self.battery_pct}%了且没插电")

    def _poll_network(self):
        ok = False
        try:
            requests.get("https://open.bigmodel.cn", timeout=5)
            ok = True
        except Exception:
            ok = False
        if ok and not self.net_ok:
            gap = ""
            if self._net_off_since:
                mins = int((time.time() - self._net_off_since) / 60)
                gap = f"，断了约{mins}分钟"
            self.net_ok = True
            self._net_off_since = None
            self._on_event("net_on", f"网络恢复了{gap}")
        elif not ok and self.net_ok:
            self.net_ok = False
            self._net_off_since = time.time()
            self._on_event("net_off", "网络断了")
        elif not ok and self._net_off_since is None:
            self._net_off_since = time.time()

    def _poll_presence(self):
        thr = self.cfg.away.idle_threshold_min * 60
        voice_recent = (self._last_voice_ts is not None
                        and time.time() - self._last_voice_ts < thr)
        away_now = idle_seconds() >= thr and not voice_recent
        if away_now and not self.user_away:
            self.user_away = True
            mins = int(idle_seconds() / 60)
            self._on_event("user_away", f"主人离开电脑{mins}分钟了")
        elif not away_now and self.user_away:
            self.user_away = False
            self._on_event("user_back", "主人回到电脑前了")
