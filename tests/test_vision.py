# -*- coding: utf-8 -*-
"""B3 视觉双路径测试：
A) direct: claude -p 让大脑直接 Read jpg（取决于 GLM anthropic 端点是否接受图片）
B) describe: 智谱 glm-4.5v 原生 API base64 转述
"""
import base64
import json
import os
import subprocess
import sys
import time

import requests

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(BASE, "snapshots", "test_camera.jpg")


def test_direct():
    print("== 路径A direct: 大脑直接读图 ==")
    prompt = f"请用 Read 工具读取 {os.path.relpath(IMG, BASE)} 这张照片，然后用一句话描述你看到了什么。如果读不了图就回复『无法读图』。"
    p = subprocess.run(
        ["claude", "-p", "--output-format", "json", "--allowedTools", "Read"],
        cwd=BASE, input=prompt.encode("utf-8"), capture_output=True, timeout=120,
    )
    try:
        data = json.loads(p.stdout.decode("utf-8", errors="replace"))
        txt = data.get("result", "")
        print(f"   [{'PASS' if ('无法' not in txt and len(txt) > 10) else 'FAIL'}] {txt[:150]}")
        return "无法" not in txt and len(txt) > 10
    except Exception as e:
        print("   [FAIL] 解析失败", e)
        return False


def test_describe():
    print("== 路径B describe: glm-4.5v 转述 ==")
    key = os.environ.get("ANTHROPIC_AUTH_TOKEN", "")
    b64 = base64.b64encode(open(IMG, "rb").read()).decode()
    r = requests.post(
        "https://open.bigmodel.cn/api/paas/v4/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": "glm-4.5v",
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    {"type": "text", "text": "用中文约80字描述这张照片的要点：几个人、在做什么、环境。"},
                ],
            }],
            "max_tokens": 300,
        },
        timeout=60,
    )
    try:
        txt = r.json()["choices"][0]["message"]["content"]
        print(f"   [PASS] {txt[:150]}")
        return True
    except Exception as e:
        print(f"   [FAIL] HTTP {r.status_code}: {r.text[:200]}")
        return False


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "both"
    if which in ("both", "a"): test_direct()
    if which in ("both", "b"): test_describe()
