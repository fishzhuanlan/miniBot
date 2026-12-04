# -*- coding: utf-8 -*-
"""各类事件的中文 prompt 模板（发给大脑 claude -p 的内容）。"""
import datetime


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M (%A)")


WEEK_CN = {0: "周一", 1: "周二", 2: "周三", 3: "周四", 4: "周五", 5: "周六", 6: "周日"}


def _now_cn() -> str:
    n = datetime.datetime.now()
    return f"{n.strftime('%Y年%m月%d日')} {WEEK_CN[n.weekday()]} {n.strftime('%H:%M')}"


def startup(status: str, first_boot: bool) -> str:
    head = "【启动】" + ("这是你第一次醒来。" if first_boot else "你刚被唤醒。")
    return (
        f"{head}现在是{_now_cn()}，{status}。\n"
        "按你的 CLAUDE.md 行事：先读记忆，再决定怎么向主人打招呼（夜间则【沉默】并把这次醒来写进日志）。"
    )


def speech(text: str, status: str, is_wake: bool) -> str:
    tag = "唤醒" if is_wake else "对话"
    body = text if text.strip() else "（主人只叫了你的名字，没说别的）"
    return f"【听到·{tag}】{body}\n（现在 {_now_cn()}；{status}。需要看东西的话，第一行回【看一眼】。）"


def look_followup(desc: str) -> str:
    return f"【视觉】这是刚才那张照片的内容：{desc}\n现在正常回复主人（别忘了之前的对话语境）。"


def heartbeat(status: str, minutes_since_user: int) -> str:
    who = "主人很久没说话了" if minutes_since_user > 120 else f"主人上次说话是{minutes_since_user}分钟前"
    return (
        f"【心跳】{_now_cn()}。{status}，{who}。\n"
        "你是巡逻模式（便宜模型）：没事输出【沉默】；该写日志就追加一行；有值得提醒的（非夜间）才说一句。"
    )


def system(kind: str, detail: str) -> str:
    return f"【系统】{detail}。（{_now_cn()}）简短处理：该提醒就说一句（夜间用【沉默】），值得记的就写日志。事件类型: {kind}"


def night_journal() -> str:
    return (
        f"【夜间整理】现在是 {_now_cn()}，刚进入夜间模式。\n"
        "请把今天 memory/journal/ 里的日志读一遍，压缩成几行要点（用 Edit 整理，别丢重要信息），"
        "并把值得长期记住的写进 owner.md / identity.md。然后【沉默】。"
    )


def shutdown() -> str:
    return (
        f"【关机】你要休息了（{_now_cn()}）。请收尾：把今天值得记住的事总结追加到 "
        "memory/journal/ 今天的文件末尾，必要时更新 MEMORY.md 索引，然后跟主人简短道别。"
    )
