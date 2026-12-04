# -*- coding: utf-8 -*-
"""日志：handler 挂在 "minibot" 基 logger 上，子 logger 自动向上传播。"""
import logging
import os
from logging.handlers import RotatingFileHandler

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_initialized = False


def get_logger(name: str = "minibot") -> logging.Logger:
    global _initialized
    base = logging.getLogger("minibot")
    if not _initialized:
        base.setLevel(logging.DEBUG)
        base.propagate = False
        os.makedirs(os.path.join(BASE, "logs"), exist_ok=True)
        fh = RotatingFileHandler(
            os.path.join(BASE, "logs", "minibot.log"),
            maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8",
        )
        fh.setFormatter(logging.Formatter("%(asctime)s [%(name)s] [%(levelname)s] %(message)s"))
        base.addHandler(fh)
        sh = logging.StreamHandler()
        sh.setLevel(logging.INFO)
        sh.setFormatter(logging.Formatter("[%(name)s] %(message)s"))
        base.addHandler(sh)
        _initialized = True
    return logging.getLogger(f"minibot.{name}")
