# -*- coding: utf-8 -*-
"""事件模型与总线：优先级队列 + 合并抑制。"""
import queue
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional


class EventType(Enum):
    STARTUP = 1        # 开机
    SHUTDOWN = 2       # 关机
    WAKE_SPEECH = 3    # 唤醒词命中（payload: text, 可能空串）
    CONV_SPEECH = 4    # 会话窗口内的语音（payload: text）
    AUDIO_SEGMENT = 5  # 原始语音段（payload: wav bytes）→ 主循环做 ASR
    HEARTBEAT = 6      # 心跳巡逻
    SYSTEM = 7         # 系统事件（payload: kind, detail）
    LOOK_RESULT = 8    # 【看一眼】的回传（payload: text/photo_path）
    REMINDER = 9       # 定时提醒到点（payload: text）


# 数值越小越优先
PRIORITY = {
    EventType.STARTUP: 0,
    EventType.SHUTDOWN: 0,
    EventType.WAKE_SPEECH: 1,
    EventType.CONV_SPEECH: 1,
    EventType.LOOK_RESULT: 1,
    EventType.AUDIO_SEGMENT: 1,
    EventType.REMINDER: 2,
    EventType.SYSTEM: 2,
    EventType.HEARTBEAT: 3,
}


@dataclass(order=True)
class Event:
    sort_key: tuple = field(compare=True)
    type: EventType = field(compare=False)
    payload: Dict[str, Any] = field(compare=False, default_factory=dict)

    def __init__(self, type: EventType, payload: Dict[str, Any] = None, seq: int = 0):
        self.sort_key = (PRIORITY[type], seq)
        self.type = type
        self.payload = payload or {}


class EventBus:
    """线程安全事件队列，带少量合并规则。"""

    def __init__(self):
        self._q: "queue.PriorityQueue[Event]" = queue.PriorityQueue()
        self._seq = 0
        self._lock = threading.Lock()
        self._heartbeat_pending = False
        self._in_conversation = False
        self._shutdown = False

    def put(self, ev_type: EventType, payload: Dict[str, Any] = None):
        if self._shutdown and ev_type != EventType.SHUTDOWN:
            return
        # 合并规则
        if ev_type == EventType.HEARTBEAT:
            if self._in_conversation:      # 对话中不发心跳
                return
            if self._heartbeat_pending:    # 已有未消费心跳则丢弃
                return
            self._heartbeat_pending = True
        if ev_type in (EventType.WAKE_SPEECH, EventType.CONV_SPEECH, EventType.LOOK_RESULT):
            self._in_conversation = True
            self._heartbeat_pending = False  # 对话激活，旧心跳作废
        with self._lock:
            self._seq += 1
            self._q.put(Event(ev_type, payload, self._seq))

    def get(self, timeout: Optional[float] = None) -> Optional[Event]:
        try:
            ev = self._q.get(timeout=timeout)
        except queue.Empty:
            return None
        if ev.type == EventType.HEARTBEAT:
            self._heartbeat_pending = False
        return ev

    def exit_conversation(self):
        self._in_conversation = False

    def in_conversation(self) -> bool:
        return self._in_conversation

    def shutdown(self):
        self._shutdown = True
