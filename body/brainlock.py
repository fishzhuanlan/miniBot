# -*- coding: utf-8 -*-
"""跨进程大脑调用锁：同一时刻只允许一个 claude -p 写入共享会话。
（chat.py 与 main.py 是两个进程，都要在调用大脑前后加锁）
"""
import os
import time
from contextlib import contextmanager

from .logutil import get_logger

log = get_logger("brainlock")
PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "state", "brain.lock")


@contextmanager
def brain_lock(timeout_s: float = 320, stale_s: float = 400):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    t0 = time.time()
    fd = None
    while True:
        try:
            fd = os.open(PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break  # 拿到锁
        except FileExistsError:
            # 陈锁检测：锁文件超过 stale_s 没更新视为持有者已死，强制夺取
            try:
                age = time.time() - os.path.getmtime(PATH)
                if age > stale_s:
                    log.warning("发现陈锁(%.0fs)，夺取", age)
                    os.remove(PATH)
                    continue
            except OSError:
                pass
            if time.time() - t0 > timeout_s:
                log.warning("等锁超时，冒险继续（可能并发写会话）")
                break
            time.sleep(0.5)
    try:
        if fd is not None:
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            fd = None
        yield
    finally:
        if fd is not None:
            os.close(fd)
        try:
            os.remove(PATH)
        except OSError:
            pass
