# -*- coding: utf-8 -*-
"""B1 大脑测试：claude -p 无头模式往返。
1) 基本往返：stdin 中文 prompt → JSON 解析
2) 身份测试：确认读到 CLAUDE.md（自称小灵）
3) 记忆测试：让大脑写 journal，验证文件工具
4) resume：第二轮 --resume 记得上文
5) 便宜模型：--model glm-4.5-air 可用
"""
import json
import os
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def brain_ask(prompt: str, extra_args: list = None, timeout: int = 120) -> dict:
    args = ["claude", "-p", "--output-format", json.__name__ if False else "json",
            "--allowedTools", "Read Write Edit Glob Grep"]
    if extra_args:
        args += extra_args
    t0 = time.time()
    p = subprocess.run(
        args, cwd=BASE, input=prompt.encode("utf-8"),
        capture_output=True, timeout=timeout,
    )
    out = p.stdout.decode("utf-8", errors="replace")
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return {"ok": False, "raw": out[:500], "stderr": p.stderr.decode("utf-8", "replace")[:500]}
    data["elapsed_s"] = round(time.time() - t0, 1)
    data["ok"] = (p.returncode == 0 and not data.get("is_error", False))
    return data


def check(name: str, cond: bool, detail: str = ""):
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name} {detail}")
    return cond


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else "all"

    if only in ("all", "1"):
        r = brain_ask("用一句话自我介绍。")
        check("1.基本往返", r.get("ok"), f"耗时{r.get('elapsed_s')}s")
        print("   回复:", (r.get("result") or r.get("raw", ""))[:120])
        sid = r.get("session_id")
        check("  拿到session_id", bool(sid), str(sid)[:20] if sid else "")

    if only in ("all", "2"):
        r = brain_ask("你是谁？住在哪里？一句话。")
        txt = r.get("result", "")
        check("2.身份=小灵", ("小灵" in txt), txt[:100])

    if only in ("all", "3"):
        r = brain_ask("把「大脑连通测试成功」这句话追加到今天的 journal 里（memory/journal/，注意日期），然后回复『记好了』。")
        txt = r.get("result", "")
        check("3.记忆写入", "记好" in txt, txt[:80])
        import datetime
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        jpath = os.path.join(BASE, "memory", "journal", f"{today}.md")
        content = open(jpath, encoding="utf-8").read() if os.path.exists(jpath) else ""
        check("  journal落盘", "大脑连通测试成功" in content)

    if only in ("all", "4"):
        r1 = brain_ask("我的幸运数字是 4396，记住它就行，回复『好』。")
        sid = r1.get("session_id")
        check("4a.第一轮", r1.get("ok"))
        r2 = brain_ask("我的幸运数字是多少？只回数字。", extra_args=["--resume", sid] if sid else [])
        check("4b.resume记得", "4396" in (r2.get("result") or ""), (r2.get("result") or "")[:60])

    if only in ("all", "5"):
        r = brain_ask("回复四个字：巡逻正常", extra_args=["--model", "glm-4.5-air"])
        check("5.巡逻模型", r.get("ok") and "巡逻" in (r.get("result") or ""), (r.get("result") or "")[:60])


if __name__ == "__main__":
    main()
