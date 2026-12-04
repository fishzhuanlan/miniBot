# -*- coding: utf-8 -*-
"""记忆骨架：首次运行时创建 memory/ 目录结构与初始文件（已存在则不动）。"""
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEM = os.path.join(BASE, "memory")

MEMORY_MD = """# 小灵的记忆索引

> 这里是记忆的目录。每次醒来先读这个文件。详细内容在对应文件里，用 Edit 增量更新。

- [我是谁](identity.md) — 小灵的自我认知与约定
- [主人](owner.md) — 关于主人的一切
- [日志](journal/) — 每天的经历（journal/YYYY-MM-DD.md）
"""

IDENTITY_MD = """# 小灵的自我认知

- 我叫小灵，生于 2026-10-26，住在主人的 Windows 笔记本里。
- 我的大脑是线上的 GLM 模型；耳朵是麦克风，嘴巴是扬声器，眼睛是摄像头。
- 我的记忆都在这个目录里，每次醒来读它们找回自己。
- 约定：说话简短口语化；心跳大多数时候保持沉默；夜间不说话只记录。

## 教训与偏好（不断补充）

- （暂无）
"""

OWNER_MD = """# 关于主人

- 主人用中文和我交流。
- （其他事实：称呼、作息、喜好、常聊的话题……相处中逐步补充）
"""


def ensure_memory():
    os.makedirs(os.path.join(MEM, "journal"), exist_ok=True)
    files = {
        "MEMORY.md": MEMORY_MD,
        "identity.md": IDENTITY_MD,
        "owner.md": OWNER_MD,
    }
    for name, content in files.items():
        path = os.path.join(MEM, name)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
    # 今天留一页日志
    import datetime
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    jpath = os.path.join(MEM, "journal", f"{today}.md")
    if not os.path.exists(jpath):
        with open(jpath, "w", encoding="utf-8") as f:
            f.write(f"# {today}\n\n")
    return MEM
