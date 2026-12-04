# -*- coding: utf-8 -*-
"""小灵的卡通形象：屏幕右下角一朵 Claude 风星芒，跟着身体日志变表情。

听（有人说话）→ 竖起波纹   想（大脑转圈）→ 眼睛上看+头顶泡泡
说（嘴巴在播）→ 嘴巴一张一合   夜间 23-8 → 闭眼打瞌睡   平时 → 眨眼发呆

拖动挪位置，右键退出。python avatar.py 直接跑，不碰麦克风不占音频。
状态全靠尾随 logs/minibot.log 推断，身体代码零改动。
头像下面挂 GLM 套餐剩余额度百分比（后台线程每 10 分钟查一次官方 monitor API）。
"""
import ctypes
import json
import math
import os
import random
import re
import socket
import threading
import time
import tkinter as tk
import urllib.request

# 高分屏按物理像素渲染，窗口不被系统拉伸发虚
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

BASE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE, "logs", "minibot.log")

W, H = 300, 356                 # 窗口尺寸（物理像素）；底部多留 ~56px 挂两行额度文字
CX, CY, R = 150, 156, 126       # 脸圆心与光芒外端半径
FACE_R = 62                     # 中央脸盘半径
BG = "#010203"                  # 透明色钥匙（窗外区域全透明）
LOCK_ADDR = ("127.0.0.1", 47613)  # 单实例锁端口（bat/WMI/手动都可能拉起）

_lock = None


def acquire_lock() -> bool:
    """占不上端口说明已有一只在跑，安静退出防重复。"""
    global _lock
    try:
        _lock = socket.socket()
        _lock.bind(LOCK_ADDR)
        return True
    except OSError:
        return False

CORAL = "#D97757"               # 星芒主色（Claude 同款珊瑚橙）
CORAL_D = "#BE9180"             # 夜间变暗
CREAM = "#F5EFE6"               # 五官（奶油白）
BLUSH = "#EFA487"               # 腮红（比主色浅的粉橙）
STATE_TTL = {"listen": 2.5, "think": 25.0, "speak": 8.0}


class Avatar:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("小灵")
        self.root.overrideredirect(True)                # 无边框
        self.root.attributes("-topmost", True)          # 悬浮置顶
        self.root.wm_attributes("-transparentcolor", BG)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"+{sw - W - 40}+{sh - H - 100}")
        self.cv = tk.Canvas(self.root, width=W, height=H, bg=BG,
                            highlightthickness=0)
        self.cv.pack()

        self.state = "idle"          # idle / listen / think / speak / night
        self.until = 0.0             # 临时状态的到期时刻
        self.phase = 0.0             # 动画相位
        self.blink_at = time.time() + random.uniform(2, 4)
        self.blinking = 0.0          # >0 = 正在眨眼（剩余秒数）
        self.body_check_at = 0.0     # 身体存活检查时刻
        self.quota_text = ""         # 套餐剩余额度文字（空 = 还没查到）
        self.reset_text = ""         # 窗口重置时刻文字
        self.quota_at = 0.0          # 下次额度查询时刻
        self.quota_busy = False      # 查询线程在跑，别重复拉

        self._drag = None
        self.cv.bind("<Button-1>", self._grab)
        self.cv.bind("<B1-Motion>", self._move)
        self.cv.bind("<Button-3>", lambda e: self.root.destroy())

        self._log = open(LOG_PATH, "rb")
        self._log.seek(0, os.SEEK_END)
        self.tick()

    # ---------- 日志尾随 → 状态 ----------
    def poll_log(self):
        for raw in self._log.read().splitlines():
            line = raw.decode("utf-8", "replace")
            if "小灵说: " in line:
                n = len(line.split("小灵说: ", 1)[1])
                self.set("speak", min(30.0, 1.8 + n / 4.5))
            elif "语音开始" in line or "听到一段" in line:
                self.set("listen", 2.5)
            elif re.search(r"(对话: |唤醒!|门卫放行|· 执行|· 思考)", line):
                self.set("think", 25.0)
            elif ("大脑保持沉默" in line or "ok=True" in line
                    or "ok=False" in line):
                if self.state == "think":
                    self.set("idle", 0)

    def set(self, state, ttl):
        # 说 > 想 > 听：高优先级状态不被低优先级覆盖（同帧日志多条）
        rank = {"speak": 3, "think": 2, "listen": 1}
        if state == "idle" or rank.get(state, 0) >= rank.get(self.state, 0):
            self.state, self.until = state, time.time() + ttl

    def night_now(self):
        h = time.localtime().tm_hour
        return h >= 23 or h < 8

    def body_alive(self) -> bool:
        """身体(main.py)休眠了小脸也自动收起——跟生共死。"""
        try:
            pid = int(open(os.path.join(BASE, "state", "minibot.pid")).read().strip())
            import psutil
            return psutil.pid_exists(pid)
        except Exception:
            return True   # 没读到就别乱自杀

    # ---------- 套餐额度 ----------
    def fetch_quota(self):
        """后台线程里查 5 小时窗口剩余额度（TOKENS_LIMIT），失败下轮再试。"""
        try:
            req = urllib.request.Request(
                "https://open.bigmodel.cn/api/monitor/usage/quota/limit",
                headers={"Authorization": os.environ.get("ANTHROPIC_AUTH_TOKEN", ""),
                         "Accept-Language": "en-US,en"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8"))
            for item in data.get("data", {}).get("limits", []):
                if item.get("type") == "TOKENS_LIMIT":
                    left = 100 - int(item.get("percentage", 0))
                    self.quota_text = f"额度 {left}%"
                    if item.get("nextResetTime"):       # 毫秒时间戳 → HH:MM
                        t = time.localtime(item["nextResetTime"] / 1000)
                        self.reset_text = time.strftime("%H:%M", t) + " 重置"
        except Exception:
            self.quota_at = time.time() + 60   # 网络抖动就 1 分钟后重试
        finally:
            self.quota_busy = False

    # ---------- 主循环 ----------
    def tick(self):
        if time.time() > self.body_check_at:
            self.body_check_at = time.time() + 5
            if not self.body_alive():
                self.root.destroy()
                return
        try:
            self.poll_log()
        except Exception:
            pass
        if time.time() > self.quota_at and not self.quota_busy:
            self.quota_busy = True
            self.quota_at = time.time() + 600      # 10 分钟一查
            threading.Thread(target=self.fetch_quota, daemon=True).start()
        if self.until and time.time() > self.until:
            self.state, self.until = "idle", 0.0
        if self.night_now() and self.state != "speak":
            self.state = "night"
        if time.time() > self.blink_at:
            self.blinking, self.blink_at = 0.16, time.time() + random.uniform(2.2, 4.5)
        if self.blinking > 0:
            self.blinking -= 0.08
        self.phase += 0.14
        self.draw()
        self.root.after(80, self.tick)

    # ---------- 画 ----------
    # 星芒本体 = 官方图标轮廓多边形（avatar_shape.RAY_POLYS），整体呼吸/旋转

    def draw(self):
        cv = self.cv
        cv.delete("all")
        s = self.state
        cx, cy = CX, CY + (2.5 * ((self.phase / 3) % 2 - 1) if s == "idle" else 0)
        spin = self.phase * 0.05 if s == "think" else 0.0      # 想事情整朵缓转
        color = CORAL_D if s == "night" else CORAL

        k = 1.0                             # 星芒整体缩放（呼吸感）
        if s == "speak":                    # 说话：整体随声音鼓动
            k = 1 + 0.06 * abs((self.phase * 1.5) % 2 - 1)
        elif s == "listen":                 # 竖耳：张开
            k = 1.05
        elif s == "idle":                   # 平时轻微呼吸
            k = 1 + 0.015 * math.sin(self.phase / 2)
        elif s == "night":
            k = 0.92
        # 12 根圆头光芒等角分布，主副交替错落，从脸盘边探出
        for i in range(12):
            ang = spin + i * math.pi / 6
            L = R * (1.0 if i % 2 == 0 else 0.8) * k
            r0 = (FACE_R - 8) * k
            dx, dy = math.sin(ang), -math.cos(ang)
            cv.create_line(cx + dx * r0, cy + dy * r0,
                           cx + dx * L, cy + dy * L,
                           width=22, fill=color, capstyle="round")
        cv.create_oval(cx - FACE_R * k, cy - FACE_R * k,
                       cx + FACE_R * k, cy + FACE_R * k,
                       fill=color, outline="")

        # 眼睛（奶油白，眨眼变横线）
        eye_y = cy - 14
        look = -9 if s == "think" else 0    # 想事情眼睛往上看
        closed = self.blinking > 0 or s == "night"
        for ex in (cx - 26, cx + 26):
            if closed:
                cv.create_line(ex - 10, eye_y, ex + 10, eye_y,
                               width=4, fill=CREAM, capstyle="round")
            else:
                ew, eh = (11, 14) if s == "listen" else (10, 13)
                cv.create_oval(ex - ew, eye_y + look - eh, ex + ew, eye_y + look + eh,
                               fill=CREAM, outline="")

        # 腮红（夜里不画）
        if s != "night":
            for bx in (cx - 44, cx + 44):
                cv.create_oval(bx - 9, cy + 8, bx + 9, cy + 24,
                               fill=BLUSH, outline="")

        # 嘴
        if s == "speak":                    # 等化器跳柱
            for i in range(5):
                bx = cx - 30 + i * 15
                h = 6 + 10 * abs((self.phase * 1.3 + i * 0.8) % 2 - 1)
                cv.create_rectangle(bx - 4, cy + 40 - h, bx + 4, cy + 40,
                                    fill=CREAM, outline="")
        elif s == "think":                  # 三点犹豫
            for i in range(3):
                if int(self.phase * 2) % 3 >= i:
                    cv.create_oval(cx - 10 + i * 10 - 3, cy + 28,
                                   cx - 10 + i * 10 + 3, cy + 34,
                                   fill=CREAM, outline="")
        elif s == "night":                  # 熄灯横线
            cv.create_line(cx - 17, cy + 32, cx + 17, cy + 32,
                           width=4, fill="#8C7266", capstyle="round")
        else:                               # 微笑弧
            cv.create_arc(cx - 20, cy + 14, cx + 20, cy + 50,
                          start=200, extent=140, style="arc", width=4, outline=CREAM)

        # 状态配件
        if s == "listen":                   # 外圈声波
            for i, r in enumerate((100, 116)):
                a = 60 + 15 * ((self.phase + i) % 2)
                cv.create_arc(cx - r, cy - r, cx + r, cy + r,
                              start=205 - a / 2, extent=a, style="arc",
                              width=3, outline=color)
        elif s == "think":                  # 思考泡泡
            for i, (bx, by, br) in enumerate(((cx + 66, cy - 72, 4),
                                              (cx + 81, cy - 90, 5),
                                              (cx + 99, cy - 108, 7))):
                if int(self.phase * 2) % 3 >= i:
                    cv.create_oval(bx - br, by - br, bx + br, by + br,
                                   fill=CREAM, outline="")
        elif s == "night":                  # Zzz
            for i, (zx, zy, fs) in enumerate(((cx + 68, cy - 66, 14),
                                              (cx + 86, cy - 90, 18),
                                              (cx + 108, cy - 116, 22))):
                if int(time.time()) % 4 > i:
                    cv.create_text(zx, zy, text="z", font=("Segoe UI", fs, "bold"),
                                   fill=CREAM)

        # 额度 + 重置时刻（头像正下方两行，暖灰小字，夜里更暗；没查到就不画）
        gray = "#6B6059" if s == "night" else "#9C948B"
        if self.quota_text:
            cv.create_text(cx, H - 34, text=self.quota_text,
                           font=("Segoe UI", 12), fill=gray)
        if self.reset_text:
            cv.create_text(cx, H - 14, text=self.reset_text,
                           font=("Segoe UI", 10), fill=gray)

    # ---------- 拖动 ----------
    def _grab(self, e):
        self._drag = (e.x, e.y)

    def _move(self, e):
        if self._drag:
            x = self.root.winfo_x() + e.x - self._drag[0]
            y = self.root.winfo_y() + e.y - self._drag[1]
            self.root.geometry(f"+{x}+{y}")


if __name__ == "__main__":
    if not acquire_lock():
        raise SystemExit(0)
    Avatar().root.mainloop()
