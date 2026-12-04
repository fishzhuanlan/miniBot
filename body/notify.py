# -*- coding: utf-8 -*-
"""主动联系主人：微信推送。支持 Server酱（默认）/ PushPlus 两个通道。
密钥文件不进 git：state/serverchan.sendkey / state/pushplus.token。
失败只记日志不抛异常。
"""
import os
import time
from typing import Optional

import requests

from .config import Config
from .logutil import get_logger

log = get_logger("notify")


class Notifier:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._token: Optional[str] = None
        self._last_push = 0.0

    def _key_file(self) -> str:
        n = self.cfg.notify
        return (n.sendkey_file if n.channel == "serverchan" else n.token_file)

    def _load_token(self) -> Optional[str]:
        if self._token:
            return self._token
        path = os.path.join(self.cfg.base_dir, self._key_file())
        try:
            if os.path.exists(path):
                t = open(path, encoding="utf-8").read().strip()
                if t:
                    self._token = t
        except OSError:
            pass
        return self._token

    def push(self, title: str, content: str = "") -> bool:
        """推送一条消息到主人微信。带最小间隔限流，失败安全。"""
        token = self._load_token()
        if not token:
            log.info("未配置推送密钥(%s)，跳过: %s", self._key_file(), title)
            return False
        now = time.time()
        if now - self._last_push < self.cfg.notify.min_interval_s:
            log.info("推送限流，跳过: %s", title)
            return False
        try:
            if self.cfg.notify.channel == "serverchan":
                r = requests.post(
                    f"https://sctapi.ft07.com/send/{token}.send",
                    data={"title": title[:32], "desp": content or title},
                    timeout=15)
                ok = r.json().get("code") == 0
            else:  # pushplus
                r = requests.post("https://www.pushplus.plus/send", json={
                    "token": token, "title": title[:100],
                    "content": content or title, "template": "txt",
                }, timeout=15)
                ok = r.json().get("code") == 200
            if ok:
                self._last_push = now
                log.info("已推送到主人微信: %s", title)
                return True
            log.warning("推送失败(%s): %s", self.cfg.notify.channel,
                        r.text[:200])
        except Exception as e:
            log.warning("推送异常: %s", e)
        return False
