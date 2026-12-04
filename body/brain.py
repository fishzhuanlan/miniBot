# -*- coding: utf-8 -*-
"""大脑封装：claude -p 无头模式（stream-json 流式）。

契约：
- prompt 走 stdin（UTF-8 bytes），规避 Windows 命令行 GBK/长度限制
- --output-format stream-json --verbose → 逐事件解析：
  执行过程（调了什么工具/工具返回/中间思考）实时打进日志，
  主人能在 start.bat 窗口里看到大脑正在干嘛，而不是只等最终结果
- 最终 result 事件给 result / session_id / is_error / total_cost_usd
- 会话窗口内追问用 --resume <sid>；失败自动降级为新会话
- 超时 kill 子进程树（claude 是 node，可能有子进程）
"""
import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Optional

from .config import Config
from .logutil import get_logger

log = get_logger("brain")

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass
class BrainResult:
    ok: bool = False
    result: str = ""          # 最终文本 = 要说的话（或含协议标签首行）
    session_id: Optional[str] = None
    cost_usd: float = 0.0
    error: Optional[str] = None
    degraded_to_new: bool = False  # resume 失败降级了


def _fmt_tool_input(name: str, inp: dict) -> str:
    """工具调用参数压缩成一行可读文本。"""
    if not isinstance(inp, dict):
        return str(inp)[:120]
    if name == "Bash":
        return str(inp.get("command", ""))[:120]
    if name in ("Read", "Write", "Edit", "Glob", "Grep"):
        return str(inp.get("file_path") or inp.get("pattern") or "")[:120]
    if name in ("WebSearch", "WebFetch"):
        return str(inp.get("query") or inp.get("url") or "")[:120]
    return json.dumps(inp, ensure_ascii=False)[:120]


class _StreamParser:
    """逐行解析 claude 的 stream-json 事件，实时打日志，收留最终 result。"""

    def __init__(self):
        self.final: Optional[dict] = None

    def feed(self, line: str):
        line = line.strip()
        if not line:
            return
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            return  # claude 偶发的非 JSON 提示行，忽略
        t = ev.get("type")
        if t == "assistant":
            for c in (ev.get("message") or {}).get("content") or []:
                if c.get("type") == "tool_use":
                    log.info("· 执行%s: %s", c.get("name"),
                             _fmt_tool_input(c.get("name"), c.get("input")))
                elif c.get("type") == "text" and c.get("text", "").strip():
                    log.info("· 思考: %s",
                             c["text"].strip()[:80].replace("\n", " "))
        elif t == "user":
            for c in (ev.get("message") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    body = c.get("content")
                    if isinstance(body, list):
                        body = " ".join(str(x.get("text", "")) for x in body
                                        if isinstance(x, dict))
                    log.info("· 结果: %s", str(body)[:100].replace("\n", " "))
        elif t == "result":
            self.final = ev


class Brain:
    def __init__(self, cfg: Config):
        self.cfg = cfg

    def ask(self, prompt: str, *, resume_session: Optional[str] = None,
            model: Optional[str] = None, timeout_s: Optional[int] = None,
            allowed_tools: Optional[str] = None) -> BrainResult:
        timeout_s = timeout_s or self.cfg.brain.timeout_s
        args = ["claude", "-p", "--output-format", "stream-json",
                "--verbose",
                "--allowedTools", allowed_tools or self.cfg.brain.tools_patrol]
        if model:
            args += ["--model", model]
        if resume_session:
            args += ["--resume", resume_session]
        t0 = time.time()
        p = subprocess.Popen(
            args, cwd=BASE,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        parser = _StreamParser()
        reader_exc = []

        def reader():
            try:
                for line in p.stdout:
                    parser.feed(line.decode("utf-8", errors="replace"))
            except Exception as e:  # 读管道崩了别带倒主流程
                reader_exc.append(e)

        th = threading.Thread(target=reader, daemon=True)
        th.start()
        try:
            p.stdin.write(prompt.encode("utf-8"))
            p.stdin.close()
        except Exception:
            pass  # 进程提前死也无所谓，下面 wait 会发现
        try:
            p.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            # Windows 上 kill 直接子进程杀不掉 node 孤儿（它握着管道），
            # 必须树状杀 claude.cmd → node 全家，管道关闭后 reader 才能结束
            self._kill_tree(p)
            try:
                p.wait(timeout=10)
            except Exception:
                pass
            log.warning("大脑超时(%ss)，已树杀", timeout_s)
            return BrainResult(ok=False, error=f"timeout after {timeout_s}s")
        th.join(timeout=5)

        data = parser.final
        if data is None:
            err = (p.stderr.read() or b"").decode("utf-8", errors="replace")[:300]
            log.error("大脑没有输出最终结果 rc=%s stderr=%s", p.returncode, err)
            return BrainResult(ok=False,
                               error=f"no result event (rc={p.returncode})")

        ok = (p.returncode == 0 and not data.get("is_error", False))
        r = BrainResult(
            ok=ok,
            result=(data.get("result") or "").strip(),
            session_id=data.get("session_id"),
            cost_usd=float(data.get("total_cost_usd") or 0.0),
            error=None if ok else (data.get("result") or "unknown")[:200],
        )
        # token 用量进日志（input=新算 cache=缓存读 out=输出）
        u = data.get("usage") or {}
        log.info("tokens in=%s cache=%s out=%s",
                 u.get("input_tokens"), u.get("cache_read_input_tokens"),
                 u.get("output_tokens"))
        # resume 会话失效（被清理等）→ 用新会话重试一次
        if not ok and resume_session and self._looks_like_resume_failure(r.error or ""):
            log.warning("resume 失效，降级新会话重试")
            r2 = self.ask(prompt, model=model, timeout_s=timeout_s)
            r2.degraded_to_new = True
            return r2
        log.info("brain %.1fs ok=%s cost=%.4f$ model=%s resume=%s | %s",
                 time.time() - t0, ok, r.cost_usd, model or "default",
                 bool(resume_session), r.result[:60].replace("\n", " "))
        return r

    @staticmethod
    def _looks_like_resume_failure(err: str) -> bool:
        k = err.lower()
        return ("session" in k and ("no conversation" in k or "not found" in k)) or "resume" in k

    @staticmethod
    def _kill_tree(p: subprocess.Popen):
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                           capture_output=True, timeout=15)
        except Exception as e:
            log.warning("树杀失败: %s", e)
            try:
                p.kill()
            except Exception:
                pass

    @staticmethod
    def _looks_like_resume_failure(err: str) -> bool:
        k = err.lower()
        return ("session" in k and ("no conversation" in k or "not found" in k)) or "resume" in k

    @staticmethod
    def _kill_tree(p: subprocess.Popen):
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                           capture_output=True, timeout=15)
        except Exception as e:
            log.warning("树杀失败: %s", e)
            try:
                p.kill()
            except Exception:
                pass
