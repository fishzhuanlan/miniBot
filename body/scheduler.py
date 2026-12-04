# -*- coding: utf-8 -*-
"""心跳调度：定时心跳（主人离开时降频）+ 昼夜切换 + 快照清理。

不直接调 brain——只往 EventBus 扔 HEARTBEAT / SYSTEM(night_on/night_off) 事件，
由主循环统一消费（天然单飞）。
"""
import datetime
import json
import os
import threading
import time
from typing import Callable, Optional

from .config import Config
from .events import EventBus, EventType
from .logutil import get_logger

log = get_logger("scheduler")


def is_night(cfg: Config, now: Optional[datetime.datetime] = None) -> bool:
    now = now or datetime.datetime.now()
    h = now.hour
    s, e = cfg.night.start_hour, cfg.night.end_hour
    return (h >= s) if s > e else (s <= h < e) if s < e else True


class Scheduler:
    def __init__(self, cfg: Config, bus: EventBus, get_away: Callable[[], bool]):
        self.cfg = cfg
        self.bus = bus
        self._get_away = get_away
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_heartbeat = 0.0
        self._last_night: Optional[bool] = None
        self._last_cleanup_day: Optional[str] = None

    def start(self):
        self._last_heartbeat = time.time()  # 开机问候后再开始计心跳
        self._thread = threading.Thread(target=self._run, name="sched", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    # ---------- 定时提醒（state/reminders.json，大脑写入，10s 精度检查） ----------

    def _check_reminders(self):
        path = os.path.join(self.cfg.base_dir, "state", "reminders.json")
        if not os.path.exists(path):
            return
        try:
            with open(path, encoding="utf-8") as f:
                items = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            log.warning("reminders.json 读不了(%s)，跳过本轮", e)
            return
        due, keep = [], []
        now = datetime.datetime.now()
        for it in items:
            try:
                at = datetime.datetime.strptime(str(it.get("at", "")),
                                                "%Y-%m-%d %H:%M")
                (due if at <= now else keep).append(it)
            except (ValueError, TypeError):
                keep.append(it)  # 格式不对先留着，别弄丢
        if not due:
            return
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(keep, f, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
        except OSError as e:
            log.error("重写 reminders.json 失败: %s", e)
            return
        for it in due:
            text = str(it.get("text", "")).strip() or "（未注明内容）"
            log.info("定时提醒到点: %s", text)
            self.bus.put(EventType.REMINDER, {"text": text, "at": str(it.get("at"))})

    def _run(self):
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception as e:
                log.error("调度异常: %s", e)
            self._stop.wait(10)  # 10s 粒度检查

    def _tick(self):
        now = time.time()
        self._check_reminders()
        # ---- 昼夜切换 ----
        night = is_night(self.cfg)
        if self._last_night is None:
            self._last_night = night
            if night:
                self.bus.put(EventType.SYSTEM, {"kind": "night_on",
                                                "detail": "启动时已是夜间模式"})
        elif night != self._last_night:
            self._last_night = night
            if night:
                self.bus.put(EventType.SYSTEM, {"kind": "night_on",
                                                "detail": "进入夜间模式，顺手整理今天的日志吧"})
            else:
                self.bus.put(EventType.SYSTEM, {"kind": "night_off",
                                                "detail": "天亮了，夜间模式结束"})
        # ---- 心跳 ----
        interval = (self.cfg.heartbeat.away_interval_min if self._get_away()
                    else self.cfg.heartbeat.interval_min) * 60
        if now - self._last_heartbeat >= interval:
            self._last_heartbeat = now
            self.bus.put(EventType.HEARTBEAT, {})
        # ---- 快照清理（每天一次） ----
        today = datetime.date.today().isoformat()
        if self._last_cleanup_day != today:
            self._last_cleanup_day = today
            try:
                from .eyes import cleanup_snapshots
                cleanup_snapshots(self.cfg)
            except Exception as e:
                log.warning("快照清理失败: %s", e)
