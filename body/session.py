# -*- coding: utf-8 -*-
"""共享会话状态：文字终端(chat.py)与语音守护进程(main.py)通过
state/session.json 共享同一段对话（conv_session_id + last_user_ts），
实现两个通道的短期上下文互通。
"""
import json
import os
import time
from typing import Dict, Optional

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(BASE, "state", "session.json")


def load() -> Dict:
    try:
        with open(PATH, encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, json.JSONDecodeError):
        return {}


def save(updates: Dict):
    """合并式原子写入。"""
    data = load()
    data.update(updates)
    data["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, PATH)


def get_conv_session() -> Optional[str]:
    return load().get("conv_session_id")


def get_last_user_ts() -> float:
    return float(load().get("last_user_ts") or 0)


def touch(session_id: Optional[str] = None):
    """主人有新输入时调用：刷新活跃时间，可选更新会话id。"""
    upd = {"last_user_ts": time.time()}
    if session_id:
        upd["conv_session_id"] = session_id
    save(upd)


def in_window(window_min: float) -> bool:
    return time.time() - get_last_user_ts() < window_min * 60
