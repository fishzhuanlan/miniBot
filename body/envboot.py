# -*- coding: utf-8 -*-
"""环境自举：独立启动（双击 start.bat / 计划任务）时没有 Claude Code 注入的
环境变量，从 ~/.claude/settings.json 的 env 块补齐 ANTHROPIC_* 配置。
"""
import json
import os
from typing import Dict

from .logutil import get_logger

log = get_logger("envboot")

NEEDED = [
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "ANTHROPIC_DEFAULT_OPUS_MODEL",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL",
]


def ensure_env() -> Dict[str, str]:
    """缺哪个补哪个（setdefault，不覆盖已有）。返回本次注入的变量名列表。"""
    missing = [k for k in NEEDED if not os.environ.get(k)]
    if not missing:
        return {}
    path = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")
    try:
        with open(path, encoding="utf-8") as f:
            env_block = (json.load(f) or {}).get("env", {}) or {}
    except (OSError, json.JSONDecodeError) as e:
        log.error("读取 %s 失败: %s", path, e)
        return {}
    injected = {}
    for k in missing:
        if env_block.get(k):
            os.environ[k] = str(env_block[k])
            injected[k] = k
    if injected:
        log.info("环境自举完成: %s", ", ".join(injected))
    else:
        log.warning("settings.json 里也没有这些变量: %s", ", ".join(missing))
    return injected
