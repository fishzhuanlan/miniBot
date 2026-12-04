# -*- coding: utf-8 -*-
"""眼睛：摄像头快照 + 两种看图方式（direct=大脑直接读图 / describe=glm-4.5v转述）。"""
import base64
import datetime
import os
import threading
from typing import Optional

from .config import Config
from .logutil import get_logger

log = get_logger("eyes")

# 摄像头同一时刻只能开一个，加锁串行
_cam_lock = threading.Lock()


def snapshot(cfg: Config) -> Optional[str]:
    """拍一张照片存 snapshots/，返回相对路径；失败返回 None。"""
    import cv2
    with _cam_lock:
        cap = None
        try:
            cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            if not cap.isOpened():
                log.warning("摄像头打不开")
                return None
            frame = None
            ok = False
            for _ in range(3):  # 自动曝光预热
                ok, frame = cap.read()
                if ok:
                    break
                import time; time.sleep(0.1)
            if not ok or frame is None:
                return None
            os.makedirs(os.path.join(cfg.base_dir, "snapshots"), exist_ok=True)
            name = datetime.datetime.now().strftime("snapshots/%Y%m%d_%H%M%S.jpg")
            path = os.path.join(cfg.base_dir, name)
            cv2.imwrite(path, frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            return name  # 相对 cwd=minibot 的路径，大脑 Read 用
        except Exception as e:
            log.error("快照失败: %s", e)
            return None
        finally:
            if cap is not None:
                cap.release()


def describe(path_rel: str, cfg: Config) -> str:
    """备胎路径：glm-4.5v 把图转成中文描述（大脑端点不支持图片时用）。"""
    import requests
    v = cfg.vision
    full = os.path.join(cfg.base_dir, path_rel)
    b64 = base64.b64encode(open(full, "rb").read()).decode()
    key = os.environ.get(cfg.asr.api_key_env, "")
    r = requests.post(
        v.url,
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": v.model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    {"type": "text", "text": "用中文约80字描述这张照片的要点：几个人、在做什么、环境，有无异常。"},
                ],
            }],
            "max_tokens": 300,
        },
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


def cleanup_snapshots(cfg: Config, retention_hours: int = None):
    """清掉超期的临时照片。"""
    import time
    hours = retention_hours or cfg.vision.retention_hours
    snap_dir = os.path.join(cfg.base_dir, "snapshots")
    if not os.path.isdir(snap_dir):
        return
    cutoff = time.time() - hours * 3600
    for f in os.listdir(snap_dir):
        p = os.path.join(snap_dir, f)
        try:
            if f.endswith(".jpg") and os.path.getmtime(p) < cutoff:
                os.remove(p)
        except OSError:
            pass
